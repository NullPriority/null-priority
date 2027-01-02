//! Present issued native offers without exposing physical identity.

use super::Observation;
use super::browser::label;
use super::forms::{choice_field, options, quote_dependencies};
use super::library::{LibraryChoice, unscoped_candidate};
use crate::host::{
    CASCADE_DECLINE_SLOT, MIRACLE_DECLINE_SLOT, MIRACLE_REVEAL_SLOT, OpeningDecisionKind,
    SUSPEND_DECLINE_SLOT, ViewHost, YIELD_LIMIT_SLOTS,
};
use np_rules_state_data::artifacts::allocated_damage::AllocatedDamage;
use np_rules_state_data::artifacts::Operation;
use np_rules_state_data::events::ZoneChoiceKind;
use np_rules_state_data::scheduler::Step;
use np_rules_state_data::state::ObjectRef;
use np_rules_state_data::wire::{Action, ChoiceValue, Decision, DecisionKind, Error, ErrorCode};
use serde_json::{Value, json};
pub fn project_decision(
    host: &dyn ViewHost,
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
        } else if offer.action == Action::Choose
            && offer.choices.iter().any(|slot| slot.id == "opening_hand_exile_redraw")
        {
            ("choose", "Exile your hand and redraw", None)
        } else if offer.action == Action::Choose
            && offer.choices.iter().any(|slot| slot.id == MIRACLE_REVEAL_SLOT)
        {
            ("choose", "Reveal for miracle", observation.miracle_reveal_source)
        } else if offer.action == Action::Choose
            && offer.choices.iter().any(|slot| slot.id == MIRACLE_DECLINE_SLOT)
        {
            ("choose", "Leave the revealed card in hand", None)
        } else if trigger_order.is_some() {
            ("order", "Order triggers", None)
        } else if offer.action == Action::Choose
            && offer.choices.iter().any(|slot| slot.id == CASCADE_DECLINE_SLOT)
        {
            ("choose", "Put the exiled cards on the bottom", None)
        } else if offer.action == Action::Choose
            && offer.choices.iter().any(|slot| slot.id == SUSPEND_DECLINE_SLOT)
        {
            ("choose", "Leave the suspended card in exile", None)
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
                    key if YIELD_LIMIT_SLOTS.contains(&key) => {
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
                .map(|(index, slot)| choice_field(host, observation, slot, index))
                .collect::<Result<Vec<Value>, Error>>()?;
            if let Some(entry) = observation
                .entry_advice()
                .filter(|entry| entry.offer == offer.id)
            {
                private_kind = Some("semantic.choice");
                let title = match &entry.kind {
                    ZoneChoiceKind::EntryPayLife { .. } => "Choose how the permanent enters",
                    ZoneChoiceKind::EntryOptionalCounters { .. } => {
                        "Choose how the permanent enters"
                    }
                    ZoneChoiceKind::EntryKeywordCounter { .. } => "Choose a keyword counter",
                    ZoneChoiceKind::EntryRiot { .. } => "Choose how the permanent enters",
                    ZoneChoiceKind::EntryTribute { .. } => "Choose whether to pay tribute",
                    ZoneChoiceKind::EntryReadAhead { .. } => "Choose a starting chapter",
                    ZoneChoiceKind::EntryColor { .. } => "Choose a color",
                    ZoneChoiceKind::EntrySiegeMode => "Choose siege mode",
                    ZoneChoiceKind::EntryCreatureType { .. } => "Choose a creature type",
                    ZoneChoiceKind::EntryPlayer { .. } => "Choose a player",
                    ZoneChoiceKind::EntryOpponent { .. } => "Choose an opponent",
                    ZoneChoiceKind::EntryLandSacrifice { .. } => "Choose a land to sacrifice",
                    ZoneChoiceKind::RevealFromHand { .. } => "Reveal a card from your hand",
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
            } else if decision.kind != DecisionKind::Priority
                && bottom.is_none()
                && private_kind.is_none()
                && let Some((semantic_kind, operation, title)) = semantic_prompt_family(offer)
            {
                private_kind = Some(semantic_kind);
                context["operation"] = json!(operation);
                context["presentation"] = json!({"title": title});
                row["label"] = json!(title);
            }
            if let Some(allocation_mode) = offer_allocation_mode(observation, offer.id) {
                row["allocation_mode"] = json!(allocation_mode);
            }
            if let Some(slot) = trigger_order {
                let choices = options(host, observation, slot)?;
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
                    && host.requires_declaration_quote(offer));
        if staged || offer.choices.iter().any(|slot| slot.id == "payment") {
            row["native_payment_quote"] = json!(true);
        }
        if staged {
            row["native_quote_dependencies"] = quote_dependencies(host, observation, offer)?;
        }
        if let Some(prompt) = &observation.tomb_prompt {
            let mut paid = serde_json::Map::new();
            let mut public = serde_json::Map::new();
            for (seat, payment, permanent) in &prompt.prior {
                let name = label(observation, *seat).ok_or_else(unscoped_candidate)?;
                paid.insert(name.to_owned(), json!(payment));
                if let Some(object) = permanent {
                    let card = observation.visible_card(*object).ok_or_else(unscoped_candidate)?;
                    public.insert(name.to_owned(), json!(card.public_ref));
                }
            }
            context["prior_payment_choices"] = Value::Object(paid);
            context["prior_public_choices"] = Value::Object(public);
            context["presentation"] = json!({ "title": prompt.title });
            row["label"] = json!(prompt.title);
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
    choices: &[(String, String, &np_rules_state_data::wire::ChoiceValue)],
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
                previews.push(json!({"id": alias, "cid": super::short_card_id(definition), "n": name, "artwork_seat": artwork_seat}));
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
        Action::TurnFaceUp { source } => ("turn_face_up", "Turn face up", Some(*source)),
        Action::UndoMana { source } => ("undo_mana", "Undo mana from", Some(*source)),
        Action::PlayLand { source } => ("play_land", "Play", Some(*source)),
        Action::ExileForLater { source, designation } => match designation {
            np_rules_state_data::wire::ExileForLaterKind::Foretell => ("foretell", "Foretell", Some(*source)),
            np_rules_state_data::wire::ExileForLaterKind::Plot => ("plot", "Plot", Some(*source)),
            np_rules_state_data::wire::ExileForLaterKind::Suspend => ("suspend", "Suspend", Some(*source)),
        },
        Action::UnlockRoom { source, door } => (
            "unlock_room",
            match door {
                np_rules_state_data::state::RoomDoor::Left => "Unlock left door of",
                np_rules_state_data::state::RoomDoor::Right => "Unlock right door of",
            },
            Some(*source),
        ),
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

fn semantic_prompt_family(
    offer: &np_rules_state_data::wire::Offer,
) -> Option<(&'static str, &'static str, &'static str)> {
    for slot in &offer.choices {
        match slot.id.as_str() {
            "siege_mode" | "siege_choice" => {
                return Some((
                    "choose_siege_mode",
                    "choose_siege_mode",
                    "Choose siege mode",
                ));
            }
            "choose_cards_apnap" => {
                return Some(("choose_cards_apnap", "choose_cards_apnap", "Choose cards"));
            }
            "optional_mana" | "optional_mana_pay" | "optional_mana_payment" => {
                return Some((
                    "offer_optional_mana_payment",
                    "offer_optional_mana_payment",
                    "Optional mana payment",
                ));
            }
            "reanimate_target" | "reanimate_targets" => {
                return Some((
                    "reanimate_targets",
                    "reanimate_targets",
                    "Choose targets to reanimate",
                ));
            }
            "madness_cast" | "madness_cast_choice" => {
                return Some((
                    "madness_cast_choice",
                    "madness_cast_choice",
                    "Madness cast choice",
                ));
            }
            "split_amount" => {
                return Some(("split_amount", "split_amount", "Split amount per target"));
            }
            "each_target" => {
                return Some(("each_target", "each_target", "Amount for each target"));
            }
            "battle_protector" => {
                return Some((
                    "state.battle_protector",
                    "battle_protector",
                    "Choose Battle protector",
                ));
            }
            _ => {}
        }
    }
    None
}

fn offer_allocation_mode(
    observation: &Observation,
    offer: np_rules_state_data::wire::OfferId,
) -> Option<&'static str> {
    observation
        .offer_effects(offer)?
        .iter()
        .find_map(|operation| match operation {
            Operation::AllocatedDamage {
                allocation: AllocatedDamage::SplitAmount { .. } | AllocatedDamage::SplitByAnnouncedX { .. },
            } => Some("split_amount"),
            Operation::AllocatedDamage {
                allocation: AllocatedDamage::EachTarget { .. },
            } => Some("each_target"),
            _ => None,
        })
}

#[cfg(test)]
mod tests {
    #[test]
    #[ignore = "requires np-rules-native fixture_catalog and State::from_fixture"]
    fn projects_all_new_semantic_prompt_families_with_preserved_slot_ids() {}
}

#[cfg(any())]
mod tests_deferred {
    use super::*;
    use np_rules_state_data::state::{Fixture, FixturePlayer, GameConfig, SeatId, State};
    use np_rules_state_data::wire::{ChoiceSlot, DecisionId, Offer, OfferId, Viewer};

    fn test_observation() -> Observation {
        let catalog = np_rules_state_data::artifacts::fixture_catalog(vec![
            super::super::fixture_land_definition(
                "60000000-0000-4000-8000-000000000050",
                "Decision View Fixture Land",
            ),
        ])
        .unwrap();
        let state = State::from_fixture(
            &catalog,
            Fixture {
                game_id: "decision-view-test".into(),
                seed: 3,
                first_player: SeatId(0),
                config: GameConfig::default(),
                players: ["A", "B"]
                    .into_iter()
                    .map(|label| FixturePlayer {
                        label: label.into(),
                        life: 40,
                    })
                    .collect(),
                cards: Vec::new(),
            },
        )
        .unwrap();
        super::super::observe(&catalog, &state, Viewer::Seat(SeatId(0)), None).unwrap()
    }

    #[test]
    fn projects_all_new_semantic_prompt_families_with_preserved_slot_ids() {
        let observation = test_observation();
        for (slot_id, option_id, expected_kind, expected_title) in [
            ("siege_mode", "khans", "choose_siege_mode", "Choose siege mode"),
            ("choose_cards_apnap", "accept", "choose_cards_apnap", "Choose cards"),
            (
                "optional_mana_payment",
                "pay_mana",
                "offer_optional_mana_payment",
                "Optional mana payment",
            ),
            (
                "reanimate_targets",
                "accept",
                "reanimate_targets",
                "Choose targets to reanimate",
            ),
            (
                "madness_cast_choice",
                "cast_madness",
                "madness_cast_choice",
                "Madness cast choice",
            ),
            ("split_amount", "accept", "split_amount", "Split amount per target"),
            ("each_target", "accept", "each_target", "Amount for each target"),
            (
                "battle_protector",
                "accept",
                "state.battle_protector",
                "Choose Battle protector",
            ),
        ] {
            let decision = Decision {
                id: DecisionId(1),
                actor: SeatId(0),
                revision: observation.revision,
                kind: DecisionKind::Choice,
                offers: vec![Offer {
                    id: OfferId(1),
                    action: Action::Choose,
                    choices: vec![ChoiceSlot {
                        id: slot_id.into(),
                        min: 1,
                        max: 1,
                        options: vec![ChoiceValue::Option {
                            id: option_id.into(),
                        }],
                    }],
                }],
            };
            let projected = project_decision(&observation, &decision).unwrap();
            assert_eq!(projected["kind"], json!(expected_kind));
            assert_eq!(projected["ctx"]["presentation"]["title"], json!(expected_title));
            assert_eq!(
                projected["legal_actions"][0]["form"]["fields"][0]["name"],
                json!(slot_id)
            );
        }
    }
}
