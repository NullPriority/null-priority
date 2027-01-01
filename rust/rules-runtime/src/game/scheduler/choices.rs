use super::opening::{BOTTOM, bottom_timing, mulligan_penalty, mulligan_reason_slot};
use super::placement;
use super::MulliganBottomTiming;
use super::types::{PendingDecision, PendingKind};
use super::{EFFECT_CHOICE_OFFER, invalid_state, stack, turn};
use crate::game::actions::{self, PriorityContext};
use crate::game::artifacts::{AbilityKind, ActivationResult, Catalog, Keyword};
use crate::game::combat;
use crate::game::events::{
    DestructionChoice, DestructionSelection, ReplacementChoice, ReplacementSelection, TriggerId,
    TriggerOrder, ZoneSelection,
};
use crate::game::sba::{self, SbaChoice, SbaSelection};
use crate::game::state::{ObjectRef, SeatId, State, Zone};
use crate::game::wire::{
    Action, ChoiceSlot, ChoiceValue, Decision, Error, ErrorCode, Offer, OfferId, Selection, Target,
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
            let choices = if penalty != 0 && bottom_timing(state) == MulliganBottomTiming::NativeCombinedKeep {
                vec![hand_slot(state, seat, BOTTOM, penalty)?]
            } else {
                Vec::new()
            };
            let mut offers = vec![offer(0, Action::Keep, choices)];
            if penalty < state.config().opening_hand_size {
                let reason = mulligan_reason_slot(catalog, state, seat)?.into_iter().collect();
                offers.push(offer(1, Action::Mulligan, reason));
                if let Some(slot) = super::opening_hand_redraw::offer_slot(state, catalog, seat)? {
                    offers.push(offer(2, Action::Choose, vec![slot]));
                }
            }
            offers
        }
        PendingKind::OpeningBottom => {
            let group = state.scheduler.opening.bottom.as_ref()
                .ok_or_else(|| invalid_state("Opening bottom grant has no cohort"))?;
            group.validate(state, seat)?;
            vec![offer(
                0,
                Action::Choose,
                vec![hand_slot(state, seat, BOTTOM, mulligan_penalty(state, seat)?)?],
            )]
        }
        PendingKind::Priority => {
            let mut offers = vec![offer(0, Action::Pass, Vec::new())];
            offers.extend(actions::priority_offers(
                state,
                catalog,
                &seat,
                priority_context(state, seat),
            )?);
            if stack_has_split_second(catalog, state) {
                // CR 702.61a-b: While a spell with split second is on the stack,
                // players can't cast spells or activate non-mana abilities. Special
                // actions (such as playing a land or turning a permanent face up)
                // and mana abilities remain legal.
                offers.retain(|offer| action_allowed_under_split_second(catalog, &offer.action));
            }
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
            if *count == 0 {
                return Err(invalid_state(
                    "Cleanup discard decision requires at least one card",
                ));
            }
            let slot = hand_slot(state, seat, "discard", *count)?;
            if slot.options.len() < *count {
                return Err(invalid_state(
                    "Cleanup discard exceeds available cards in hand",
                ));
            }
            vec![offer(0, Action::Choose, vec![slot])]
        }
        PendingKind::Combat { prompt, .. } => {
            vec![combat::offer(catalog, state, seat, *prompt)?]
        }
        PendingKind::ManaRetention(request) => super::mana_retention::offers(catalog, state, seat, request)?,
        PendingKind::CombatReplacement(continuation) => {
            vec![offer(
                0,
                Action::Choose,
                vec![damage_replacement_slot(continuation.choice())],
            )]
        }
        PendingKind::Effect(continuation) => {
            if continuation.actor() != seat {
                return Err(invalid_state("Pending effect changed its responding actor"));
            }
            let entry = stack(state)
                .last()
                .ok_or_else(|| invalid_state("Effect choice has no active stack entry"))?;
            if let Some(request) = continuation.bounded_hand_cast_request() {
                crate::game::effects::validate_continuation(state, catalog, entry, continuation)?;
                request.offers(state, catalog, entry)?
            } else {
                let choices = continuation.choice_slots(state, catalog, entry)?;
                let mut offers = vec![offer(EFFECT_CHOICE_OFFER.0, Action::Choose, choices)];
                offers.extend(continuation.pending_child_cast_offers(state, catalog, entry)?);
                offers
            }
        }
        PendingKind::TopLibraryCast(window) => super::top_library_cast::offers(state, catalog, window, seat)?,
        PendingKind::Runestone(window) => super::runestone::offers(state, catalog, window, seat)?,
        PendingKind::MiracleReveal(frame) => {
            frame.validate(state, catalog, seat)?;
            vec![offer(0, Action::Choose, vec![frame.request.slot(state, catalog, seat)?])]
        }
        PendingKind::MiracleCast { parent } => {
            super::miracle::cast_offers(state, catalog, *parent, seat)?
        }
        PendingKind::CascadeCast { parent, scan } => {
            super::cascade::decision_offers(state, catalog, *parent, *scan, seat)?
        }
        PendingKind::SiegeDefeat(decision) => super::siege::offers(state, catalog, decision, seat)?,
        PendingKind::SuspendCast { parent } => {
            super::suspend::decision_offers(state, catalog, *parent, seat)?
        }
        PendingKind::Entry(frame) => {
            frame.validate(catalog, state, seat)?;
            vec![frame.offer()?]
        }
        PendingKind::WardPayment(request) => {
            let entry = stack(state)
                .last()
                .ok_or_else(|| invalid_state("Ward payment has no resolving trigger"))?;
            if !entry.targets_checked || request.payer != seat || request.resolving != entry.id {
                return Err(invalid_state("Ward payment changed its resolving trigger or payer"));
            }
            let offered = actions::open_ward_payment(state, catalog, (**request).clone())?;
            vec![offer(0, Action::Choose, offered.slots)]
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
            SbaChoice::BattleProtector { options, .. } => vec![offer(
                0,
                Action::Choose,
                vec![choice_slot(
                    BATTLE_PROTECTOR_SLOT,
                    1,
                    options.iter().map(|&seat| ChoiceValue::Target {
                        target: Target::Player { seat },
                    }),
                )],
            )],
        },
        PendingKind::StateBasedDestruction { continuation, .. } => {
            vec![offer(
                0,
                Action::Choose,
                vec![destruction_replacement_slot(sba::destruction_choice(
                    continuation,
                ))],
            )]
        }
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
            if request.triggers.is_empty() {
                return Err(invalid_state(
                    "Trigger ordering decision requires at least one trigger",
                ));
            }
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
        kind: pending.kind.decision_kind(),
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

/// CR 702.61: True when any spell currently on the stack has split second.
pub(super) fn stack_has_split_second(catalog: &Catalog, state: &State) -> bool {
    stack(state).iter().any(|entry| {
        entry.object.kind == super::StackKind::Spell
            && catalog
                .card(&entry.object.program.card)
                .is_some_and(|card| card.keywords.contains(&Keyword::SplitSecond))
    })
}

/// CR 605.1a: An activated mana ability could add mana, requires no target,
/// and is not a loyalty ability.
pub(super) fn is_mana_ability(catalog: &Catalog, ability_id: &str) -> bool {
    let Some(ability) = catalog.ability(ability_id) else {
        return false;
    };
    matches!(
        &ability.kind,
        AbilityKind::Activated { activation }
            if matches!(activation.result, ActivationResult::Mana(_))
                && ability.targets.is_empty()
                && ability.target_groups.is_empty()
                && activation.cost.loyalty_delta.is_none()
    )
}

/// CR 702.61a-b: Under split second, spells cannot be cast and non-mana
/// activated abilities cannot be activated. Pass, concede, mana abilities,
/// mana undo, and special actions remain allowed.
pub(super) fn action_allowed_under_split_second(catalog: &Catalog, action: &Action) -> bool {
    match action {
        Action::Cast { .. } => false,
        Action::Activate { ability, .. } => is_mana_ability(catalog, ability),
        Action::Pass
        | Action::Concede
        | Action::TurnFaceUp { .. }
        | Action::UndoMana { .. }
        | Action::PlayLand { .. }
        | Action::ExileForLater { .. }
        | Action::UnlockRoom { .. }
        | Action::Keep
        | Action::Mulligan
        | Action::DeclareAttackers
        | Action::DeclareBlockers
        | Action::AssignCombatDamage
        | Action::CommanderZone { .. }
        | Action::ChooseTriggerTargets { .. }
        | Action::Choose => true,
    }
}

pub(super) fn cleanup_discard_count(
    catalog: &Catalog,
    state: &State,
    seat: SeatId,
) -> Result<usize, Error> {
    use crate::game::layers::{HandLimit, hand_limit};
    Ok(match hand_limit(state, catalog, seat)? {
        HandLimit::Limited(maximum) => state
            .objects_in(seat, Zone::Hand)
            .len()
            .saturating_sub(maximum),
        HandLimit::Unlimited => 0,
    })
}

pub(super) fn objects_for(selection: &Selection, id: &str) -> Result<Vec<ObjectRef>, Error> {
    let values = exact_slot_values(selection, id)?;
    let mut seen = BTreeSet::new();
    let mut objects = Vec::with_capacity(values.len());
    for value in values {
        let ChoiceValue::Target {
            target: Target::Object { object },
        } = value
        else {
            return Err(selection_error("Expected an object choice"));
        };
        if !seen.insert(*object) {
            return Err(selection_error("Duplicate object choice"));
        }
        objects.push(*object);
    }
    Ok(objects)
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

const BATTLE_PROTECTOR_SLOT: &str = "battle_protector";

pub(super) fn selected_sba(
    choice: &SbaChoice,
    selection: &Selection,
) -> Result<SbaSelection, Error> {
    match choice {
        SbaChoice::Commander(_) => Ok(SbaSelection::CommanderZone {
            move_to_command: selected_commander_move(selection)?,
        }),
        SbaChoice::Legend { candidates, .. } => match objects_for(selection, "keep_legend")?.as_slice() {
            [object] if candidates.contains(object) => {
                Ok(SbaSelection::KeepLegend { object: *object })
            }
            [_] => Err(selection_error("Selected legend is no longer offered")),
            _ => Err(selection_error("Expected one legendary permanent to keep")),
        },
        SbaChoice::BattleProtector { options, .. } => match exact_single_value(selection, BATTLE_PROTECTOR_SLOT)? {
            ChoiceValue::Target { target: Target::Player { seat } } if options.contains(seat) => {
                Ok(SbaSelection::BattleProtector { protector: *seat })
            }
            ChoiceValue::Target { target: Target::Player { .. } } => {
                Err(selection_error("Selected Battle protector is no longer offered"))
            }
            _ => Err(selection_error("Expected one eligible Battle protector")),
        },
    }
}

const COMMANDER_OPTIONS: [(&str, bool); 2] = [("command", true), ("remain", false)];

pub(super) fn selected_commander_move(selection: &Selection) -> Result<bool, Error> {
    decode_option_choice(
        selection,
        "commander_zone",
        &COMMANDER_OPTIONS,
        "Expected a commander destination",
    )
}

pub(super) const OPTIONAL_EFFECT_SLOT: &str = "optional_effect";

const OPTIONAL_EFFECT_OPTIONS: [(&str, crate::game::effects::OptionalAnswer); 2] = [
    ("apply", crate::game::effects::OptionalAnswer::Apply),
    ("decline", crate::game::effects::OptionalAnswer::Decline),
];

pub(crate) fn optional_effect_slot() -> ChoiceSlot {
    choice_slot(
        OPTIONAL_EFFECT_SLOT,
        1,
        [option("apply"), option("decline")],
    )
}

pub(crate) fn decode_optional_effect(
    selection: &Selection,
) -> Result<crate::game::effects::OptionalAnswer, Error> {
    decode_option_choice(
        selection,
        OPTIONAL_EFFECT_SLOT,
        &OPTIONAL_EFFECT_OPTIONS,
        "Expected an offered optional effect response",
    )
}

/// Slot and closed response domain for CR 702.35a Madness cast-or-graveyard choices.
pub(super) const MADNESS_CAST_SLOT: &str = super::replies::MADNESS_CAST;

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub(crate) enum MadnessCastAnswer {
    Cast,
    DeclineToGraveyard,
}

const MADNESS_CAST_OPTIONS: [(&str, MadnessCastAnswer); 2] = [
    ("cast", MadnessCastAnswer::Cast),
    ("decline", MadnessCastAnswer::DeclineToGraveyard),
];

pub(crate) fn madness_cast_slot() -> ChoiceSlot {
    choice_slot(MADNESS_CAST_SLOT, 1, [option("cast"), option("decline")])
}

pub(crate) fn decode_madness_cast_choice(
    selection: &Selection,
) -> Result<MadnessCastAnswer, Error> {
    decode_option_choice(
        selection,
        MADNESS_CAST_SLOT,
        &MADNESS_CAST_OPTIONS,
        "Expected an offered madness cast decision",
    )
}

/// Slot and closed response domain for `Operation::OfferOptionalManaPayment`.
pub(super) const OPTIONAL_MANA_PAYMENT_SLOT: &str = super::replies::OPTIONAL_MANA_PAYMENT;

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub(crate) enum OptionalManaAnswer {
    Pay,
    Decline,
}

const OPTIONAL_MANA_PAYMENT_OPTIONS: [(&str, OptionalManaAnswer); 2] = [
    ("pay", OptionalManaAnswer::Pay),
    ("decline", OptionalManaAnswer::Decline),
];

pub(crate) fn optional_mana_payment_slot() -> ChoiceSlot {
    choice_slot(
        OPTIONAL_MANA_PAYMENT_SLOT,
        1,
        [option("pay"), option("decline")],
    )
}

pub(crate) fn decode_optional_mana_payment(
    selection: &Selection,
) -> Result<OptionalManaAnswer, Error> {
    decode_option_choice(
        selection,
        OPTIONAL_MANA_PAYMENT_SLOT,
        &OPTIONAL_MANA_PAYMENT_OPTIONS,
        "Expected an offered optional mana payment response",
    )
}

/// Slot and closed domain for `Operation::ChooseCardsApnap` per-player selections.
pub(super) const APNAP_CARD_CHOICE_SLOT: &str = super::replies::APNAP_CARDS;

pub(crate) fn apnap_card_choice_slot(
    candidates: &[ObjectRef],
    count: usize,
) -> Result<ChoiceSlot, Error> {
    if count > candidates.len() {
        return Err(invalid_state(
            "APNAP card choice requires more cards than are offered",
        ));
    }
    let distinct: BTreeSet<_> = candidates.iter().copied().collect();
    if distinct.len() != candidates.len() {
        return Err(invalid_state(
            "APNAP card choice contains duplicate object incarnations",
        ));
    }
    Ok(choice_slot(
        APNAP_CARD_CHOICE_SLOT,
        slot_count(count)?,
        candidates.iter().copied().map(object_option),
    ))
}

pub(crate) fn decode_apnap_card_choice(
    candidates: &[ObjectRef],
    count: usize,
    selection: &Selection,
) -> Result<Vec<ObjectRef>, Error> {
    super::replies::decode_apnap_cards(selection, candidates, count, count)
}

/// Slot and closed domain for `ChooseDamageSource` selections.
pub(super) const DAMAGE_SOURCE_CHOICE_SLOT: &str = "damage_source";

pub(crate) fn damage_source_choice_slot(candidates: &[ObjectRef]) -> Result<ChoiceSlot, Error> {
    if candidates.is_empty() {
        return Err(invalid_state(
            "Damage source choice requires at least one candidate",
        ));
    }
    let distinct: BTreeSet<_> = candidates.iter().copied().collect();
    if distinct.len() != candidates.len() {
        return Err(invalid_state(
            "Damage source choice contains duplicate object incarnations",
        ));
    }
    Ok(choice_slot(
        DAMAGE_SOURCE_CHOICE_SLOT,
        1,
        candidates.iter().copied().map(object_option),
    ))
}

pub(crate) fn decode_damage_source_choice(
    candidates: &[ObjectRef],
    selection: &Selection,
) -> Result<ObjectRef, Error> {
    let values = exact_slot_values(selection, DAMAGE_SOURCE_CHOICE_SLOT)?;
    let [ChoiceValue::Target {
        target: Target::Object { object },
    }] = values
    else {
        return Err(selection_error(
            "Expected exactly one damage source object",
        ));
    };
    if !candidates.contains(object) {
        return Err(selection_error("Damage source is not offered"));
    }
    Ok(*object)
}
const REPLACEMENT_SLOT: &str = "replacement";
const ZONE_REPLACEMENTS: [(&str, ZoneSelection); 2] = [
    ("normal", ZoneSelection::Normal),
    ("command", ZoneSelection::Command),
];

pub(crate) fn damage_replacement_slot(choice: &ReplacementChoice) -> ChoiceSlot {
    replacement_slot((0..choice.alternatives.len()).map(indexed_replacement_id))
}

pub(crate) fn destruction_replacement_slot(choice: &DestructionChoice) -> ChoiceSlot {
    replacement_slot((0..choice.options.len()).map(indexed_replacement_id))
}

pub(crate) fn decode_destruction_replacement(
    choice: &DestructionChoice,
    reply: &Selection,
) -> Result<DestructionSelection, Error> {
    Ok(
        choice.options[indexed_replacement(choice.options.len(), reply)?]
            .selection
            .clone(),
    )
}

pub(crate) fn zone_replacement_slot() -> ChoiceSlot {
    replacement_slot(ZONE_REPLACEMENTS.iter().map(|(id, _)| (*id).to_owned()))
}

pub(crate) fn decode_damage_replacement(
    choice: &ReplacementChoice,
    selection: &Selection,
) -> Result<ReplacementSelection, Error> {
    Ok(
        choice.alternatives[indexed_replacement(choice.alternatives.len(), selection)?]
            .selection
            .clone(),
    )
}

pub(crate) fn decode_zone_replacement(selection: &Selection) -> Result<ZoneSelection, Error> {
    decode_option_choice(
        selection,
        REPLACEMENT_SLOT,
        &ZONE_REPLACEMENTS,
        "Replacement is no longer offered",
    )
}

/// Return only an opaque decision-local key. Rules owners bind the resulting
/// typed value to the saved proposal, affected seat, and current incarnation.
fn replacement_id(selection: &Selection) -> Result<&str, Error> {
    exact_option_id(selection, REPLACEMENT_SLOT)
        .map_err(|_| selection_error("Expected exactly one replacement option"))
}

fn replacement_slot(ids: impl IntoIterator<Item = String>) -> ChoiceSlot {
    choice_slot(
        REPLACEMENT_SLOT,
        1,
        ids.into_iter().map(|id| ChoiceValue::Option { id }),
    )
}

fn indexed_replacement(count: usize, selection: &Selection) -> Result<usize, Error> {
    let id = replacement_id(selection)?;
    (0..count)
        .find(|&index| indexed_replacement_id(index) == id)
        .ok_or_else(|| selection_error("Replacement is no longer offered"))
}

fn indexed_replacement_id(index: usize) -> String {
    format!("replacement:{index}")
}
pub(super) fn selected_trigger_order(
    request: &TriggerOrder,
    selection: &Selection,
) -> Result<Vec<TriggerId>, Error> {
    let values = exact_slot_values(selection, "trigger_order")?;
    if values.len() != request.triggers.len() {
        return Err(selection_error(
            "Trigger order must list every offered trigger exactly once",
        ));
    }
    let mut seen = BTreeSet::new();
    let mut ordered = Vec::with_capacity(values.len());
    for value in values {
        let id = request
            .triggers
            .iter()
            .find(|trigger| trigger_option(trigger.id) == *value)
            .map(|trigger| trigger.id)
            .ok_or_else(|| selection_error("Trigger is no longer offered"))?;
        if !seen.insert(id) {
            return Err(selection_error("Trigger order repeated a trigger"));
        }
        ordered.push(id);
    }
    Ok(ordered)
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
            Ok(object_option(object))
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

fn exact_slot_values<'a>(selection: &'a Selection, slot: &str) -> Result<&'a [ChoiceValue], Error> {
    match selection.choices.as_slice() {
        [input] if input.slot == slot => Ok(input.values.as_slice()),
        _ => Err(selection_error("Expected exactly the offered choice slot")),
    }
}

pub(super) fn exact_single_value<'a>(selection: &'a Selection, slot: &str) -> Result<&'a ChoiceValue, Error> {
    match exact_slot_values(selection, slot)? {
        [value] => Ok(value),
        _ => Err(selection_error("Expected exactly one choice")),
    }
}

pub(super) fn exact_option_id<'a>(selection: &'a Selection, slot: &str) -> Result<&'a str, Error> {
    match exact_single_value(selection, slot)? {
        ChoiceValue::Option { id } => Ok(id.as_str()),
        _ => Err(selection_error("Expected exactly one option choice")),
    }
}

fn decode_option_choice<T: Clone>(
    selection: &Selection,
    slot: &str,
    options: &[(&str, T)],
    error: &str,
) -> Result<T, Error> {
    let id = exact_option_id(selection, slot).map_err(|_| selection_error(error))?;
    options
        .iter()
        .find(|(offered, _)| *offered == id)
        .map(|(_, value)| value.clone())
        .ok_or_else(|| selection_error(error))
}

fn selection_error(message: &str) -> Error {
    Error::new(ErrorCode::InvalidSelection, message)
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::game::effects::OptionalAnswer;
    use crate::game::events::{
        DestructionOption, DestructionReplacement, EventId, ModifierId, ReplacementOption, Trigger,
        TriggerContext,
    };
    use crate::game::sba::CommanderZoneDecision;
    use crate::game::state::ObjectId;
    use crate::game::wire::ChoiceInput;

    fn obj(id: u64, incarnation: u32) -> ObjectRef {
        ObjectRef {
            id: ObjectId(id),
            incarnation,
        }
    }

    fn single_option_reply(slot: &str, id: &str) -> Selection {
        Selection {
            choices: vec![ChoiceInput {
                slot: slot.into(),
                values: vec![ChoiceValue::Option { id: id.into() }],
            }],
        }
    }

    fn extra_slot_reply(slot: &str, id: &str) -> Selection {
        Selection {
            choices: vec![
                ChoiceInput {
                    slot: slot.into(),
                    values: vec![ChoiceValue::Option { id: id.into() }],
                },
                ChoiceInput {
                    slot: "forged".into(),
                    values: vec![ChoiceValue::Option { id: "x".into() }],
                },
            ],
        }
    }

    fn sample_trigger(id: u64) -> Trigger {
        Trigger {
            id: TriggerId(id),
            source: Some(obj(id, 1)),
            controller: SeatId(0),
            card: "card".into(),
            ability: "ab".into(),
            cause: EventId(1),
            context: TriggerContext::None,
            source_damage: None,
            discovery: None,
            reflexive_body: Vec::new(),
            reflexive_paid_x: None,
            granted: false,
        }
    }

    #[test]
    fn option_decoders_reject_extra_slots_and_forged_ids() {
        assert_eq!(
            decode_optional_effect(&single_option_reply(OPTIONAL_EFFECT_SLOT, "apply")).unwrap(),
            OptionalAnswer::Apply
        );
        assert_eq!(
            decode_optional_effect(&single_option_reply(OPTIONAL_EFFECT_SLOT, "decline")).unwrap(),
            OptionalAnswer::Decline
        );
        assert!(decode_optional_effect(&extra_slot_reply(OPTIONAL_EFFECT_SLOT, "apply")).is_err());
        assert!(decode_optional_effect(&single_option_reply(OPTIONAL_EFFECT_SLOT, "maybe")).is_err());
        assert!(decode_optional_effect(&Selection::default()).is_err());

        assert_eq!(
            selected_commander_move(&single_option_reply("commander_zone", "command")).unwrap(),
            true
        );
        assert!(selected_commander_move(&extra_slot_reply("commander_zone", "command")).is_err());
        assert!(selected_commander_move(&single_option_reply("commander_zone", "exile")).is_err());

        assert_eq!(
            decode_zone_replacement(&single_option_reply(REPLACEMENT_SLOT, "command")).unwrap(),
            ZoneSelection::Command
        );
        assert!(decode_zone_replacement(&extra_slot_reply(REPLACEMENT_SLOT, "normal")).is_err());
        assert!(decode_zone_replacement(&single_option_reply(REPLACEMENT_SLOT, "graveyard")).is_err());
    }

    #[test]
    fn indexed_replacement_decoders_reject_out_of_range_and_extra_slots() {
        let dmg = ReplacementChoice {
            actor: SeatId(0),
            alternatives: vec![ReplacementOption {
                label: "shield".into(),
                selection: ReplacementSelection {
                    event: EventId(3),
                    modifier: ModifierId(7),
                },
            }],
        };
        assert_eq!(
            decode_damage_replacement(&dmg, &single_option_reply(REPLACEMENT_SLOT, "replacement:0"))
                .unwrap(),
            dmg.alternatives[0].selection
        );
        assert!(
            decode_damage_replacement(&dmg, &single_option_reply(REPLACEMENT_SLOT, "replacement:1"))
                .is_err()
        );
        assert!(
            decode_damage_replacement(&dmg, &extra_slot_reply(REPLACEMENT_SLOT, "replacement:0"))
                .is_err()
        );

        let destr = DestructionChoice {
            actor: SeatId(0),
            options: vec![DestructionOption {
                label: "shield_counter".into(),
                selection: DestructionSelection {
                    subject: obj(10, 2),
                    replacement: DestructionReplacement::ShieldCounter,
                },
            }],
        };
        assert_eq!(
            decode_destruction_replacement(
                &destr,
                &single_option_reply(REPLACEMENT_SLOT, "replacement:0"),
            )
            .unwrap(),
            destr.options[0].selection
        );
        assert!(
            decode_destruction_replacement(
                &destr,
                &single_option_reply(REPLACEMENT_SLOT, "replacement:1"),
            )
            .is_err()
        );
        assert!(
            decode_destruction_replacement(
                &destr,
                &extra_slot_reply(REPLACEMENT_SLOT, "replacement:0"),
            )
            .is_err()
        );
    }

    #[test]
    fn sba_and_object_decoders_reject_unoffered_duplicates_and_extra_slots() {
        let [a, b, stale] = [obj(1, 2), obj(2, 2), obj(1, 1)];
        let dup_reply = Selection {
            choices: vec![ChoiceInput {
                slot: "discard".into(),
                values: vec![object_option(a), object_option(a)],
            }],
        };
        assert!(objects_for(&dup_reply, "discard").is_err());

        let legend = SbaChoice::Legend {
            controller: SeatId(0),
            candidates: vec![a, b],
        };
        let keep_a = Selection {
            choices: vec![ChoiceInput {
                slot: "keep_legend".into(),
                values: vec![object_option(a)],
            }],
        };
        assert_eq!(
            selected_sba(&legend, &keep_a).unwrap(),
            SbaSelection::KeepLegend { object: a }
        );
        let keep_stale = Selection {
            choices: vec![ChoiceInput {
                slot: "keep_legend".into(),
                values: vec![object_option(stale)],
            }],
        };
        assert!(selected_sba(&legend, &keep_stale).is_err());

        let protector = SbaChoice::BattleProtector {
            controller: SeatId(0),
            object: a,
            options: vec![SeatId(1), SeatId(2)],
        };
        let pick_valid = Selection {
            choices: vec![ChoiceInput {
                slot: BATTLE_PROTECTOR_SLOT.into(),
                values: vec![ChoiceValue::Target {
                    target: Target::Player { seat: SeatId(2) },
                }],
            }],
        };
        assert_eq!(
            selected_sba(&protector, &pick_valid).unwrap(),
            SbaSelection::BattleProtector {
                protector: SeatId(2)
            }
        );
        let pick_forged = Selection {
            choices: vec![ChoiceInput {
                slot: BATTLE_PROTECTOR_SLOT.into(),
                values: vec![ChoiceValue::Target {
                    target: Target::Player { seat: SeatId(3) },
                }],
            }],
        };
        assert!(selected_sba(&protector, &pick_forged).is_err());

        let commander = SbaChoice::Commander(CommanderZoneDecision {
            owner: SeatId(0),
            object: a,
        });
        assert_eq!(
            selected_sba(&commander, &single_option_reply("commander_zone", "remain")).unwrap(),
            SbaSelection::CommanderZone {
                move_to_command: false
            }
        );
        assert!(selected_sba(&commander, &extra_slot_reply("commander_zone", "remain")).is_err());
    }

    #[test]
    fn trigger_order_requires_exact_unique_permutation() {
        let request = TriggerOrder {
            actor: SeatId(0),
            triggers: vec![sample_trigger(11), sample_trigger(22)],
        };
        let valid = Selection {
            choices: vec![ChoiceInput {
                slot: "trigger_order".into(),
                values: vec![trigger_option(TriggerId(22)), trigger_option(TriggerId(11))],
            }],
        };
        assert_eq!(
            selected_trigger_order(&request, &valid).unwrap(),
            vec![TriggerId(22), TriggerId(11)]
        );
        let duplicate = Selection {
            choices: vec![ChoiceInput {
                slot: "trigger_order".into(),
                values: vec![trigger_option(TriggerId(11)), trigger_option(TriggerId(11))],
            }],
        };
        assert!(selected_trigger_order(&request, &duplicate).is_err());
        let short = Selection {
            choices: vec![ChoiceInput {
                slot: "trigger_order".into(),
                values: vec![trigger_option(TriggerId(11))],
            }],
        };
        assert!(selected_trigger_order(&request, &short).is_err());
        let forged = Selection {
            choices: vec![ChoiceInput {
                slot: "trigger_order".into(),
                values: vec![trigger_option(TriggerId(11)), trigger_option(TriggerId(99))],
            }],
        };
        assert!(selected_trigger_order(&request, &forged).is_err());
        let extra_slot = Selection {
            choices: vec![
                ChoiceInput {
                    slot: "trigger_order".into(),
                    values: vec![trigger_option(TriggerId(22)), trigger_option(TriggerId(11))],
                },
                ChoiceInput {
                    slot: "extra".into(),
                    values: vec![],
                },
            ],
        };
        assert!(selected_trigger_order(&request, &extra_slot).is_err());
    }

    #[test]
    fn split_second_blocks_casts_and_non_mana_activations_only() {
        use crate::game::artifacts::{
            AbilityDefinition, ActivationAccess, ActivationCost, ActivationRequirements,
            ActivationSpec, ActivationTiming, CardDefinition, CardProvenance, CardType, ManaColor,
            ManaCost, ManaOutput, Operation, fixture_ability, fixture_catalog_v6_with_tokens,
        };
        use crate::game::scheduler::{ProgramRef, StackEntry, StackObject};
        use crate::game::state::{Fixture, FixturePlayer, GameConfig};

        let pin = "1".repeat(64);
        let split_id = "50000000-0000-0000-0000-000000000001";
        let perm_id = "50000000-0000-0000-0000-000000000002";
        let mana_ab = format!("{perm_id}:mana");
        let stack_ab = format!("{perm_id}:stack");
        let spell_ab = format!("{split_id}:spell");

        let make_card = |id: &str,
                         card_types: Vec<CardType>,
                         keywords: Vec<Keyword>,
                         abilities: Vec<AbilityDefinition>| {
            CardDefinition {
                layout: Default::default(),
                secondary_face: None,
                snow: false,
                world: false,
                id: id.into(),
                name: "Test".into(),
                card_types,
                legendary: false,
                basic: false,
                token: false,
                subtypes: vec![],
                power: None,
                toughness: None,
                keywords,
                colors: vec![ManaColor::Green],
                color_identity: vec![ManaColor::Green],
                mana_cost: Some(ManaCost {
                    generic: 1,
                    colored: [0, 0, 0, 0, 1, 0],
                }),
                aura_enchant: None,
                abilities,
                source: CardProvenance {
                    oracle_source_hash: pin.clone(),
                    rulings_source_hash: pin.clone(),
                    card_program_fingerprint: pin.clone(),
                    commander_legal: true,
                },
                    saga_final_chapter: None,
            }
        };
        let split_card = make_card(
            split_id,
            vec![CardType::Instant],
            vec![Keyword::SplitSecond],
            vec![fixture_ability(
                spell_ab.clone(),
                AbilityKind::Spell,
                vec![],
                vec![Operation::Draw { amount: 1 }],
            )],
        );
        let perm_card = make_card(
            perm_id,
            vec![CardType::Artifact],
            vec![],
            vec![
                fixture_ability(
                    format!("{perm_id}:spell"),
                    AbilityKind::Spell,
                    vec![],
                    vec![],
                ),
                AbilityDefinition {
                    id: mana_ab.clone(),
                    kind: AbilityKind::Activated {
                        activation: ActivationSpec {
                            access: ActivationAccess::BattlefieldController,
                            timing: ActivationTiming::Priority,
                            cost: ActivationCost {
                                mana: ManaCost {
                                    generic: 0,
                                    colored: [0; 6],
                                },
                                tap_source: true,
                                untap_source: false,
                                sacrifice_source: false,
                                exile_source: false,
                                discard_source: false,
                                life_payment: 0,
                                loyalty_delta: None,
                                crew_power: None,
                                energy_payment: 0,
                                selected_cost: None,
                                station: None,
                            },
                            result: ActivationResult::Mana(ManaOutput::FixedBundle([
                                0, 0, 0, 0, 1, 0,
                            ])),
                            spend_restriction: None,
                            requirements: ActivationRequirements::default(),
                        },
                    },
                    targets: vec![],
                    instructions: vec![],
                    costs: None,
                    modes: vec![],
                    mode_count: None,
                    min_modes: None,
                    max_modes: None,
                    allow_repeat_modes: false,
                    target_groups: vec![],
                },
                AbilityDefinition {
                    id: stack_ab.clone(),
                    kind: AbilityKind::Activated {
                        activation: ActivationSpec {
                            access: ActivationAccess::BattlefieldController,
                            timing: ActivationTiming::Priority,
                            cost: ActivationCost {
                                mana: ManaCost {
                                    generic: 0,
                                    colored: [0; 6],
                                },
                                tap_source: true,
                                untap_source: false,
                                sacrifice_source: false,
                                exile_source: false,
                                discard_source: false,
                                life_payment: 0,
                                loyalty_delta: None,
                                crew_power: None,
                                energy_payment: 0,
                                selected_cost: None,
                                station: None,
                            },
                            result: ActivationResult::Stack,
                            spend_restriction: None,
                            requirements: ActivationRequirements::default(),
                        },
                    },
                    targets: vec![],
                    instructions: vec![Operation::Draw { amount: 1 }],
                    costs: None,
                    modes: vec![],
                    mode_count: None,
                    min_modes: None,
                    max_modes: None,
                    allow_repeat_modes: false,
                    target_groups: vec![],
                },
            ],
        );
        let catalog = fixture_catalog_v6_with_tokens(vec![split_card, perm_card], vec![]).unwrap();
        let mut state = State::from_fixture(
            &catalog,
            Fixture {
                game_id: "split-second-test".into(),
                seed: 1,
                first_player: SeatId(0),
                config: GameConfig::default(),
                players: vec![
                    FixturePlayer {
                        label: "A".into(),
                        life: 40,
                    },
                    FixturePlayer {
                        label: "B".into(),
                        life: 40,
                    },
                ],
                cards: vec![],
            },
        )
        .unwrap();
        assert!(!stack_has_split_second(&catalog, &state));
        state.scheduler.stack.push(StackEntry {
            id: crate::game::state::StackId(1),
            trigger_context: TriggerContext::None,
            trigger_source_damage: None,
            trigger_occurrence: None,
            public_announcement: None,
            paid_cost: None,
            action_announcement: None,
            note: None,
            previous_effect_result: None,
            triggered_modes: vec![],
            triggered_target_groups: vec![],
            triggered_damage_shares: vec![],
            trigger_declaration: None,
            counter_target_snapshot: None,
            is_copy: false,
            ward_payment: None,
            reflexive_body: Vec::new(),
            reflexive_paid_x: None,
            object: StackObject {
                controller: SeatId(0),
                kind: super::super::StackKind::Spell,
                source: None,
                program: ProgramRef {
                    card: split_id.into(),
                    ability: Some(spell_ab.clone()),
                },
                targets: vec![],
            },
            instruction: 0,
            targets_checked: false,
        });
        assert!(stack_has_split_second(&catalog, &state));
        let source = obj(1, 1);
        assert!(!action_allowed_under_split_second(
            &catalog,
            &Action::Cast {
                source,
                ability: spell_ab,
            }
        ));
        assert!(!action_allowed_under_split_second(
            &catalog,
            &Action::Activate {
                source,
                ability: stack_ab,
            }
        ));
        assert!(!action_allowed_under_split_second(
            &catalog,
            &Action::Activate {
                source,
                ability: "missing:ability".into(),
            }
        ));
        assert!(action_allowed_under_split_second(
            &catalog,
            &Action::Activate {
                source,
                ability: mana_ab,
            }
        ));
        assert!(action_allowed_under_split_second(
            &catalog,
            &Action::PlayLand { source }
        ));
        assert!(action_allowed_under_split_second(
            &catalog,
            &Action::TurnFaceUp { source }
        ));
        assert!(action_allowed_under_split_second(
            &catalog,
            &Action::UndoMana { source }
        ));
        assert!(action_allowed_under_split_second(&catalog, &Action::Pass));
        assert!(action_allowed_under_split_second(
            &catalog,
            &Action::Concede
        ));
    }

    #[test]
    fn madness_optional_mana_and_apnap_decoders_enforce_closed_domains() {
        assert_eq!(
            decode_madness_cast_choice(&single_option_reply(MADNESS_CAST_SLOT, "cast")).unwrap(),
            MadnessCastAnswer::Cast
        );
        assert_eq!(
            decode_madness_cast_choice(&single_option_reply(MADNESS_CAST_SLOT, "decline")).unwrap(),
            MadnessCastAnswer::DeclineToGraveyard
        );
        assert!(
            decode_madness_cast_choice(&extra_slot_reply(MADNESS_CAST_SLOT, "cast")).is_err()
        );
        assert!(
            decode_madness_cast_choice(&single_option_reply(MADNESS_CAST_SLOT, "exile")).is_err()
        );

        assert_eq!(
            decode_optional_mana_payment(&single_option_reply(OPTIONAL_MANA_PAYMENT_SLOT, "pay"))
                .unwrap(),
            OptionalManaAnswer::Pay
        );
        assert_eq!(
            decode_optional_mana_payment(&single_option_reply(
                OPTIONAL_MANA_PAYMENT_SLOT,
                "decline"
            ))
            .unwrap(),
            OptionalManaAnswer::Decline
        );
        assert!(
            decode_optional_mana_payment(&extra_slot_reply(OPTIONAL_MANA_PAYMENT_SLOT, "pay"))
                .is_err()
        );
        assert!(
            decode_optional_mana_payment(&single_option_reply(OPTIONAL_MANA_PAYMENT_SLOT, "free"))
                .is_err()
        );

        let [a, b, c] = [obj(1, 1), obj(2, 1), obj(3, 1)];
        assert!(apnap_card_choice_slot(&[a, a], 1).is_err());
        assert!(apnap_card_choice_slot(&[a], 2).is_err());
        let slot = apnap_card_choice_slot(&[a, b, c], 2).unwrap();
        assert_eq!(slot.id, APNAP_CARD_CHOICE_SLOT);
        let pick = Selection {
            choices: vec![ChoiceInput {
                slot: APNAP_CARD_CHOICE_SLOT.into(),
                values: vec![object_option(c), object_option(a)],
            }],
        };
        assert_eq!(
            decode_apnap_card_choice(&[a, b, c], 2, &pick).unwrap(),
            vec![c, a]
        );
        let short = Selection {
            choices: vec![ChoiceInput {
                slot: APNAP_CARD_CHOICE_SLOT.into(),
                values: vec![object_option(a)],
            }],
        };
        assert!(decode_apnap_card_choice(&[a, b, c], 2, &short).is_err());
    }

    #[test]
    fn damage_source_choice_enforces_closed_domain() {
        let [a, b, c] = [obj(1, 1), obj(2, 1), obj(3, 1)];
        assert!(damage_source_choice_slot(&[]).is_err());
        assert!(damage_source_choice_slot(&[a, a]).is_err());
        let slot = damage_source_choice_slot(&[a, b]).unwrap();
        assert_eq!(slot.id, DAMAGE_SOURCE_CHOICE_SLOT);

        let valid = Selection {
            choices: vec![ChoiceInput {
                slot: DAMAGE_SOURCE_CHOICE_SLOT.into(),
                values: vec![object_option(b)],
            }],
        };
        assert_eq!(decode_damage_source_choice(&[a, b], &valid).unwrap(), b);

        let unoffered = Selection {
            choices: vec![ChoiceInput {
                slot: DAMAGE_SOURCE_CHOICE_SLOT.into(),
                values: vec![object_option(c)],
            }],
        };
        assert!(decode_damage_source_choice(&[a, b], &unoffered).is_err());
    }
}
