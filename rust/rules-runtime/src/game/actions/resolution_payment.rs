//! Mandatory answering of a private, native resolution-time mana request.

use super::activation::commit_payment;
use super::funding;
use super::payment::{
    ManaPip, PaymentQuote, PaymentWindow, Price, invalid_selection, single_number,
    solve_complex_mana_pips,
};
use super::resources::{SpendContext, SpendScope};
use super::targets::{WardCost, collect_ward_trigger_candidates};
use super::{
    bound_ability_body, bound_group, bound_mode_parts_for_entry, choice_values, live_player,
};
use crate::game::artifacts::action_targets::TargetGroupId;
use crate::game::artifacts::cost::CostSlotId;
use crate::game::artifacts::continuous::WardSacrificeScope;
use crate::game::artifacts::{CardType, Catalog, ManaColor, ManaCost, Operation, RecipientRef};
use crate::game::events::{
    DepartureCause, DepartureDemand, EventId, PaidDepartureKind, ZoneProposal, can_pay_life_with_catalog,
    departure, move_zones_for_cost, pay_life_with_event,
    publish_effect_discard,
};
use crate::game::scheduler::{StackEntry, stack};
use crate::game::state::{ManaPool, ObjectRef, SeatId, StackId, State, Zone};
use crate::game::wire::{ChoiceSlot, ChoiceValue, Error, ErrorCode, Selection, Target};
use serde::{Deserialize, Serialize};
use std::collections::BTreeSet;

mod hybrid;

const ANSWER: &str = "resolution_payment";
const WARD_ANSWER: &str = "ward_payment";
const WARD_DISCARD: &str = "ward_discard";
const WARD_EVIDENCE: &str = "ward_evidence";
const WARD_PAY_DISCARD: &str = "pay_discard";
const WARD_PAY_MANA: &str = "pay_mana";
const WARD_SACRIFICE: &str = "ward_sacrifice";
const DECLINE: &str = "decline";
const PAY: &str = "pay";

/// Scheduler retains this only when the native interpreter reaches an authored
/// payment instruction. Restore verifies the exact current program cursor and
/// rederives the price from that instruction.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct ResolutionManaRequest {
    pub(crate) resolving: StackId,
    pub(crate) payer: SeatId,
    pub(crate) price: ManaCost,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub(crate) target_spell: Option<StackId>,
    #[serde(default, skip_serializing_if = "std::ops::Not::not")]
    pub(crate) hybrid_wb: bool,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub(crate) hybrid_colors: Option<[ManaColor; 2]>,
    #[serde(default, skip_serializing_if = "no_life_cost")]
    pub(crate) life_cost: u32,
}

fn no_life_cost(cost: &u32) -> bool {
    *cost == 0
}

pub(crate) enum ResolutionPaymentAnswer {
    Declined,
    Paid(ManaPool),
}

#[derive(Clone, Copy, Eq, PartialEq)]
enum Answer {
    Decline,
    Pay,
}

fn answer_slot(payable: bool) -> ChoiceSlot {
    let named = |id: &str| ChoiceValue::Option { id: id.into() };
    let mut options = vec![named(DECLINE)];
    if payable {
        options.push(named(PAY));
    }
    ChoiceSlot {
        id: ANSWER.into(),
        options,
        min: 1,
        max: 1,
    }
}

pub(crate) fn resolution_mana_slots(
    state: &State,
    catalog: &Catalog,
    request: &ResolutionManaRequest,
) -> Result<Vec<ChoiceSlot>, Error> {
    validate_resolving(state, catalog, request)?;
    if request.hybrid_colors.is_some() {
        return hybrid::slots(state, catalog, request);
    }
    with_window(state, catalog, request, None, |payment| {
        let payable = payment.payable() && can_pay_life_with_catalog(state, catalog, request.payer, request.life_cost)?;
        let mut slots = vec![answer_slot(payable)];
        if payable {
            slots.extend(payment.slots()?);
        }
        Ok(slots)
    })
}

pub(crate) fn resolution_mana_quote(
    state: &State,
    catalog: &Catalog,
    request: &ResolutionManaRequest,
    prefix: &Selection,
) -> Result<PaymentQuote, Error> {
    validate_resolving(state, catalog, request)?;
    if request.hybrid_colors.is_some() {
        return hybrid::quote(state, catalog, request, prefix);
    }
    match answer(prefix)? {
        Some(Answer::Decline) => {
            ensure_only_answer_slot(prefix, "Declining cannot submit a mana payment")?;
            Ok(PaymentQuote {
                updates: Vec::new(),
                next: Vec::new(),
                can_finish: true,
                price: None,
            })
        }
        Some(Answer::Pay) => with_window(state, catalog, request, Some(prefix), |payment| {
            if !payment.payable() || !can_pay_life_with_catalog(state, catalog, request.payer, request.life_cost)? {
                return Err(invalid("The resolving price cannot be paid now"));
            }
            payment.quote(prefix, &payment.slots()?, Vec::new(), true)
        }),
        None => {
            if !prefix.choices.is_empty() {
                return Err(invalid("Choose whether to pay before selecting funding"));
            }
            let payable =
                with_window(state, catalog, request, None, |window| Ok(window.payable()))?
                && can_pay_life_with_catalog(state, catalog, request.payer, request.life_cost)?;
            Ok(PaymentQuote {
                updates: Vec::new(),
                next: vec![answer_slot(payable)],
                can_finish: false,
                price: None,
            })
        }
    }
}

pub(crate) fn commit_resolution_mana(
    state: &mut State,
    catalog: &Catalog,
    request: &ResolutionManaRequest,
    selection: &Selection,
) -> Result<ResolutionPaymentAnswer, Error> {
    validate_resolving(state, catalog, request)?;
    match answer(selection)? {
        Some(Answer::Decline) => {
            ensure_only_answer_slot(selection, "Declining cannot submit a mana payment")?;
            Ok(ResolutionPaymentAnswer::Declined)
        }
        Some(Answer::Pay) => {
            if !can_pay_life_with_catalog(state, catalog, request.payer, request.life_cost)? {
                return Err(invalid("The resolving life price cannot be paid now"));
            }
            let plan = with_window(state, catalog, request, Some(selection), |payment| {
                payment.plan(selection)
            })?;
            state.clear_mana_reversibility(request.payer)?;
            let spent = commit_payment(state, catalog, request.payer, plan)?;
            Ok(ResolutionPaymentAnswer::Paid(spent))
        }
        None => Err(invalid("Choose whether to pay the resolving price")),
    }
}

fn ensure_only_answer_slot(selection: &Selection, detail: &str) -> Result<(), Error> {
    if selection.choices.iter().any(|input| input.slot != ANSWER) {
        return Err(invalid(detail));
    }
    Ok(())
}

const EXTORT_PIPS: [ManaPip; 1] = [ManaPip::Hybrid(ManaColor::White, ManaColor::Black)];

fn hybrid_wb_cost(color: ManaColor) -> ManaCost {
    let mut colored = [0; 6];
    colored[color.index()] = 1;
    ManaCost {
        generic: 0,
        colored,
    }
}

fn selected_hybrid_wb_color(selection: &Selection) -> Result<Option<ManaColor>, Error> {
    const INVALID_COLOR_SLOTS: [&str; 4] = ["spend_u", "spend_r", "spend_g", "spend_c"];
    for slot in INVALID_COLOR_SLOTS {
        if single_number(selection, slot, "Expected one numeric payment amount")?
            .is_some_and(|amount| amount > 0)
        {
            return Err(invalid("Hybrid {W/B} payment accepts only {W} or {B}"));
        }
    }
    let w = single_number(selection, "spend_w", "Expected one numeric payment amount")?;
    let b = single_number(selection, "spend_b", "Expected one numeric payment amount")?;
    match (w, b) {
        (None, None) => Ok(None),
        (Some(1), None | Some(0)) => Ok(Some(ManaColor::White)),
        (None | Some(0), Some(1)) => Ok(Some(ManaColor::Black)),
        _ => Err(invalid(
            "Hybrid {W/B} payment requires exactly one mana ({W} or {B})",
        )),
    }
}

fn with_window<R>(
    state: &State,
    catalog: &Catalog,
    request: &ResolutionManaRequest,
    selection: Option<&Selection>,
    read: impl FnOnce(PaymentWindow<'_>) -> Result<R, Error>,
) -> Result<R, Error> {
    let player = live_player(state, request.payer)?;
    let sources = funding::discover(state, catalog, player)?;
    let effective_cost = if request.hybrid_colors.is_some() {
        hybrid::selected_cost(state, catalog, player, request, &sources, selection)?
    } else if request.hybrid_wb {
        let chosen = match selection {
            Some(selection) => selected_hybrid_wb_color(selection)?,
            None => None,
        };
        match chosen {
            Some(color) => hybrid_wb_cost(color),
            None => {
                let pool_color =
                    solve_complex_mana_pips(player.mana, [0; 6], 0, &EXTORT_PIPS, 0).and_then(
                        |paid| {
                            if paid.spent[ManaColor::White.index()] == 1 {
                                Some(ManaColor::White)
                            } else if paid.spent[ManaColor::Black.index()] == 1 {
                                Some(ManaColor::Black)
                            } else {
                                None
                            }
                        },
                    );
                if let Some(color) = pool_color {
                    let cost = hybrid_wb_cost(color);
                    let window = PaymentWindow::for_player(
                        state,
                        player,
                        catalog,
                        SpendScope::Context(SpendContext::RESOLUTION),
                        Price::new(&cost, 0),
                        &sources,
                        None,
                        false,
                    )?;
                    if window.payable() {
                        return read(window);
                    }
                }
                let white_cost = hybrid_wb_cost(ManaColor::White);
                let white_window = PaymentWindow::for_player(
                    state,
                    player,
                    catalog,
                    SpendScope::Context(SpendContext::RESOLUTION),
                    Price::new(&white_cost, 0),
                    &sources,
                    None,
                    false,
                )?;
                if white_window.payable() {
                    return read(white_window);
                }
                let black_cost = hybrid_wb_cost(ManaColor::Black);
                let black_window = PaymentWindow::for_player(
                    state,
                    player,
                    catalog,
                    SpendScope::Context(SpendContext::RESOLUTION),
                    Price::new(&black_cost, 0),
                    &sources,
                    None,
                    false,
                )?;
                return read(black_window);
            }
        }
    } else {
        request.price
    };
    let payment = PaymentWindow::for_player(
        state,
        player,
        catalog,
        SpendScope::Context(SpendContext::RESOLUTION),
        Price::new(&effective_cost, 0),
        &sources,
        None,
        false,
    )?;
    read(payment)
}

fn answer(selection: &Selection) -> Result<Option<Answer>, Error> {
    match choice_values(selection, ANSWER) {
        [] => Ok(None),
        [ChoiceValue::Option { id }] if id == PAY => Ok(Some(Answer::Pay)),
        [ChoiceValue::Option { id }] if id == DECLINE => Ok(Some(Answer::Decline)),
        _ => Err(invalid("Resolution accepts one offered payment answer")),
    }
}

fn validate_resolving(
    state: &State,
    catalog: &Catalog,
    request: &ResolutionManaRequest,
) -> Result<(), Error> {
    let Some((top, lower)) = stack(state)
        .split_last()
        .filter(|(entry, _)| entry.id == request.resolving)
    else {
        return Err(invalid("Resolution payment lost its exact stack item"));
    };
    let payer = if let Some(target) = request.target_spell {
        if !top
            .object
            .targets
            .contains(&crate::game::wire::Target::Stack { stack: target })
        {
            return Err(invalid("Resolution payment names a different spell target"));
        }
        lower
            .iter()
            .find(|entry| {
                entry.id == target
                    && (matches!(entry.object.kind, crate::game::scheduler::StackKind::Spell)
                        || (catalog.schema_version() >= 6
                            && top.targets_checked && top.instruction == 0 && !request.hybrid_wb
                            && top.object.kind == crate::game::scheduler::StackKind::ActivatedAbility
                            && top.object.targets == [Target::Stack { stack: target }]
                            && top.object.program.ability.as_deref()
                                .and_then(|id| catalog.ability(id))
                                .and_then(|ab| ab.hand_counter_price()) == Some(request.price)))
            })
            .map(|entry| entry.object.controller)
    } else if top.object.controller == request.payer {
        Some(top.object.controller)
    } else if authenticated_optional_mana_payer(state, catalog, top, request)? {
        Some(request.payer)
    } else {
        None
    };
    if payer != Some(request.payer) {
        return Err(invalid(
            "Resolution payment belongs to a different live payer",
        ));
    }
    Ok(())
}

fn authenticated_optional_mana_payer(
    state: &State,
    catalog: &Catalog,
    top: &StackEntry,
    request: &ResolutionManaRequest,
) -> Result<bool, Error> {
    if !top.targets_checked
        || catalog.schema_version() < 6
        || (request.price.generic == 0 && request.price.colored == [0; 6])
        || !state.player(request.payer).is_ok_and(|player| player.in_game)
    {
        return Ok(false);
    }
    let Some(card) = catalog.card(&top.object.program.card) else {
        return Ok(false);
    };
    let Some(ability_id) = top.object.program.ability.as_ref() else {
        return Ok(false);
    };
    let Some(ability) = card.abilities.iter().find(|item| &item.id == ability_id) else {
        return Ok(false);
    };
    if !top.triggered_modes.is_empty()
        && top
            .paid_cost
            .as_ref()
            .is_some_and(|paid| !paid.declaration.modes().is_empty())
    {
        return Ok(false);
    }
    let selected_modes = if !top.triggered_modes.is_empty() {
        top.triggered_modes.as_slice()
    } else {
        top.paid_cost
            .as_ref()
            .map_or(&[][..], |paid| paid.declaration.modes())
    };
    let bodies = if ability.has_mode_shape()
        && top.triggered_modes.is_empty()
        && top.paid_cost.is_none()
        && ability.effective_mode_bounds().is_some_and(|(min, _)| min == 0)
    {
        Vec::new()
    } else if selected_modes.len() <= 1 && top.triggered_modes.is_empty() {
        vec![bound_ability_body(ability, top.paid_cost.as_ref())?]
    } else {
        bound_mode_parts_for_entry(ability, top)?
    };
    let mut cursor = top.instruction;
    let mut root = None;
    for body in &bodies {
        if cursor < body.instructions.len() {
            root = Some(&body.instructions[cursor]);
            break;
        }
        cursor -= body.instructions.len();
    }
    let Some(operation) = root else {
        return Ok(false);
    };
    operation_matches_optional_mana(state, top, operation, request)
}

fn operation_matches_optional_mana(
    state: &State,
    top: &StackEntry,
    operation: &Operation,
    request: &ResolutionManaRequest,
) -> Result<bool, Error> {
    match operation {
        Operation::ChooseCardsApnap {selection} if selection.validate().is_ok() => {
            Ok(matches!(selection.action,
                crate::game::artifacts::private_selection::ApnapAction::SacrificeUnlessPay {generic}
                    if generic == request.price.generic && request.price.colored == [0;6]
                        && request.payer != top.object.controller && !request.hybrid_wb
                        && request.target_spell.is_none()))
        }
        Operation::OfferOptionalManaPayment {
            payer,
            price,
            then_body,
            else_body,
        } => {
            if price == &request.price
                && optional_mana_payer_matches(state, top, payer, request.payer)?
            {
                return Ok(true);
            }
            for child in then_body.iter().chain(else_body.iter()) {
                if operation_matches_optional_mana(state, top, child, request)? {
                    return Ok(true);
                }
            }
            Ok(false)
        }
        Operation::Sequence { body } => {
            for child in body {
                if operation_matches_optional_mana(state, top, child, request)? {
                    return Ok(true);
                }
            }
            Ok(false)
        }
        Operation::Conditional {
            then_body,
            else_body,
            ..
        } => {
            for child in then_body.iter().chain(else_body.iter()) {
                if operation_matches_optional_mana(state, top, child, request)? {
                    return Ok(true);
                }
            }
            Ok(false)
        }
        Operation::OptionalControlled { optional } => {
            for child in &optional.body {
                if operation_matches_optional_mana(state, top, child, request)? {
                    return Ok(true);
                }
            }
            Ok(false)
        }
        _ => Ok(false),
    }
}

fn object_controller_is(state: &State, object: ObjectRef, payer: SeatId) -> bool {
    match state.object(object) {
        Ok(card) if card.zone == Zone::Battlefield && !card.phased_out => card.controller == payer,
        _ => departure(state, object).is_some_and(|receipt| {
            receipt.before.object == object
                && receipt.before.origin == Zone::Battlefield
                && receipt.before.controller == payer
        }),
    }
}

fn optional_mana_payer_matches(
    state: &State,
    top: &StackEntry,
    payer_ref: &RecipientRef,
    payer: SeatId,
) -> Result<bool, Error> {
    match payer_ref {
        RecipientRef::Controller => Ok(top.object.controller == payer),
        RecipientRef::AnnouncedTarget { slot } => Ok(matches!(
            top.object.targets.get(usize::from(*slot)),
            Some(Target::Player { seat }) if *seat == payer
        )),
        RecipientRef::TargetController { slot } => Ok(matches!(
            top.object.targets.get(usize::from(*slot)),
            Some(Target::Object { object }) if object_controller_is(state, *object, payer)
        )),
        RecipientRef::TargetOwner { slot } => Ok(matches!(
            top.object.targets.get(usize::from(*slot)),
            Some(Target::Object { object })
                if departure(state, *object).is_some_and(|receipt| {
                    receipt.before.object == *object && receipt.before.owner == payer
                })
        )),
        RecipientRef::Opponents => Ok(payer != top.object.controller),
        RecipientRef::AllPlayers => Ok(true),
        RecipientRef::AnnouncedPlayerSet { group }
        | RecipientRef::OpponentGroup { group }
        | RecipientRef::TargetControllers { group } => {
            if !top.triggered_target_groups.is_empty()
                && top
                    .paid_cost
                    .as_ref()
                    .is_some_and(|paid| !paid.declaration.target_groups.is_empty())
            {
                return Ok(false);
            }
            let declared_groups = if !top.triggered_target_groups.is_empty() {
                top.triggered_target_groups.as_slice()
            } else {
                top.paid_cost
                    .as_ref()
                    .map_or(&[][..], |paid| paid.declaration.target_groups.as_slice())
            };
            let targets = bound_group(declared_groups, &top.object.targets, TargetGroupId(*group))?;
            Ok(match payer_ref {
                RecipientRef::AnnouncedPlayerSet { .. } => targets
                    .iter()
                    .any(|target| matches!(target, Target::Player { seat } if *seat == payer)),
                RecipientRef::OpponentGroup { .. } => {
                    payer != top.object.controller
                        && targets.iter().any(
                            |target| matches!(target, Target::Player { seat } if *seat == payer),
                        )
                }
                RecipientRef::TargetControllers { .. } => targets.iter().any(|target| {
                    matches!(
                        target,
                        Target::Object { object } if object_controller_is(state, *object, payer)
                    )
                }),
                _ => false,
            })
        }
        _ => Ok(false),
    }
}

fn invalid(detail: &str) -> Error {
    invalid_selection(detail)
}

/// Closed CR 702.21a Ward payment cost payload covering mana (including snow),
/// life payment, card discard, and permanent sacrifice.
#[allow(dead_code)]
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum WardPaymentCost {
    Mana {
        mana: ManaCost,
        #[serde(default)]
        snow: u16,
    },
    PayLife {
        amount: u32,
    },
    Discard {
        count: u16,
    },
    DiscardRandom,
    CollectEvidence { minimum: u16 },
    DiscardOrGeneric { generic: u16 },
    SacrificePermanent,
    Sacrifice { scope: WardSacrificeScope },
}

impl From<WardCost> for WardPaymentCost {
    fn from(cost: WardCost) -> Self {
        match cost {
            WardCost::Mana(mana) => Self::Mana { mana, snow: 0 },
            WardCost::PayLife(amount) => Self::PayLife { amount },
            WardCost::CollectEvidence(minimum) => Self::CollectEvidence { minimum },
            WardCost::DiscardOrGeneric(generic) => Self::DiscardOrGeneric { generic },
            WardCost::Discard(count) => Self::Discard { count },
            WardCost::DiscardRandom => Self::DiscardRandom,
            WardCost::SacrificePermanent => Self::SacrificePermanent,
            WardCost::Sacrifice(scope) => Self::Sacrifice { scope },
        }
    }
}

/// Trigger conditions captured before costs can change the battlefield.
pub(crate) struct PreparedWard {
    pub(crate) source: ObjectRef,
    pub(crate) controller: SeatId,
    pub(crate) card: String,
    pub(crate) cost: WardPaymentCost,
}

pub(crate) fn prepare_ward_triggers(
    state: &State,
    catalog: &Catalog,
    actor: SeatId,
    targets: &[Target],
) -> Result<Vec<PreparedWard>, Error> {
    if catalog.schema_version() < 6 || !crate::game::events::has_event_time(state) {
        return Ok(Vec::new());
    }
    collect_ward_trigger_candidates(state, catalog, actor, targets)?
        .into_iter()
        .map(|ward| {
            let card = state.object(ward.permanent).map_err(Error::from)?;
            Ok(PreparedWard {
                source: ward.permanent,
                controller: ward.controller,
                card: card.definition.clone(),
                cost: ward.cost.into(),
            })
        })
        .collect()
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct WardPaymentRequest {
    pub(crate) resolving: StackId,
    pub(crate) target_spell: StackId,
    pub(crate) payer: SeatId,
    pub(crate) ward_source: ObjectRef,
    pub(crate) cost: WardPaymentCost,
}

#[allow(dead_code)]
#[derive(Debug)]
pub(crate) enum WardPaymentAnswer {
    Declined,
    PaidMana(ManaPool),
    PaidLife { amount: u32, event: Option<EventId> },
    Discarded { events: Vec<EventId> },
    CollectedEvidence { events: Vec<EventId> },
    Sacrificed { events: Vec<EventId> },
}

fn ward_answer_slot(payable: bool) -> ChoiceSlot {
    let named = |id: &str| ChoiceValue::Option { id: id.into() };
    let mut options = vec![named(DECLINE)];
    if payable {
        options.push(named(PAY));
    }
    ChoiceSlot {
        id: WARD_ANSWER.into(),
        options,
        min: 1,
        max: 1,
    }
}

enum WardAnswer {
    Decline,
    Pay(WardPaymentCost),
}

fn ward_answer(selection: &Selection, cost: WardPaymentCost) -> Result<Option<WardAnswer>, Error> {
    let chosen = match choice_values(selection, WARD_ANSWER) {
        [] => return Ok(None),
        [ChoiceValue::Option { id }] => id.as_str(),
        _ => return Err(invalid("Ward accepts one offered payment answer")),
    };
    let answer = match (chosen, cost) {
        (DECLINE, _) => WardAnswer::Decline,
        (WARD_PAY_MANA, WardPaymentCost::DiscardOrGeneric { generic }) =>
            WardAnswer::Pay(WardPaymentCost::Mana { mana: ward_alternative_mana(generic), snow: 0 }),
        (WARD_PAY_DISCARD, WardPaymentCost::DiscardOrGeneric { .. }) =>
            WardAnswer::Pay(WardPaymentCost::Discard { count: 1 }),
        (PAY, WardPaymentCost::DiscardOrGeneric { .. }) =>
            return Err(invalid("Ward payment requires choosing discard or mana")),
        (PAY, cost) => WardAnswer::Pay(cost),
        _ => return Err(invalid("Ward accepts one offered payment answer")),
    };
    Ok(Some(answer))
}

fn ward_alternative_mana(generic: u16) -> ManaCost {
    ManaCost { generic, colored: [0; 6] }
}

fn ensure_only_ward_answer_slot(selection: &Selection, detail: &str) -> Result<(), Error> {
    if selection.choices.iter().any(|input| input.slot != WARD_ANSWER) {
        return Err(invalid(detail));
    }
    Ok(())
}

fn validate_ward_request(
    state: &State,
    request: &WardPaymentRequest,
) -> Result<(Option<String>, Option<EventId>), Error> {
    let Some((top, lower)) = stack(state)
        .split_last()
        .filter(|(entry, _)| entry.id == request.resolving)
    else {
        return Err(invalid("Ward payment lost its exact resolving trigger"));
    };
    if top.object.source != Some(request.ward_source) {
        return Err(invalid("Ward payment names a different ward source"));
    }
    if !top.targets_checked
        || top.object.kind != crate::game::scheduler::StackKind::TriggeredAbility
        || !top.object.targets.is_empty()
        || top.ward_payment != Some(request.cost)
        || !matches!(top.trigger_context, crate::game::events::TriggerContext::Ward { against, .. }
            if against == request.target_spell)
    {
        return Err(invalid("Ward payment differs from its resolving occurrence"));
    }
    let Some(target) = lower.iter().find(|entry| entry.id == request.target_spell) else {
        return Err(invalid("Ward target stack item is no longer on the stack"));
    };
    if target.object.controller != request.payer {
        return Err(invalid("Ward payment belongs to a different live payer"));
    }
    live_player(state, request.payer)?;
    match request.cost {
        WardPaymentCost::PayLife { amount } if amount == 0 || amount > i32::MAX as u32 => {
            return Err(Error::new(
                ErrorCode::InvalidArtifact,
                "Ward life cost requires a positive bounded life amount",
            ));
        }
        WardPaymentCost::CollectEvidence { minimum: 0 } | WardPaymentCost::DiscardOrGeneric { generic: 0 } => {
            return Err(Error::new(ErrorCode::InvalidArtifact, "Ward payment must be positive"));
        }
        WardPaymentCost::Discard { count } if count == 0 => {
            return Err(Error::new(
                ErrorCode::InvalidArtifact,
                "Ward discard count must be positive",
            ));
        }
        _ => {}
    }
    Ok((top.object.program.ability.clone(), super::super::effects::cause(top)))
}

fn ward_mana_window<R>(
    state: &State,
    catalog: &Catalog,
    request: &WardPaymentRequest,
    mana: &ManaCost,
    snow: u16,
    read: impl FnOnce(PaymentWindow<'_>) -> Result<R, Error>,
) -> Result<R, Error> {
    let player = live_player(state, request.payer)?;
    let sources = funding::discover(state, catalog, player)?;
    let payment = PaymentWindow::for_player(
        state,
        player,
        catalog,
        SpendScope::Context(SpendContext::RESOLUTION),
        Price::new(mana, 0).with_snow(snow),
        &sources,
        None,
        false,
    )?;
    read(payment)
}

fn ward_discard_candidates(state: &State, payer: SeatId) -> Vec<ObjectRef> {
    let mut candidates: Vec<_> = state
        .objects_in(payer, Zone::Hand)
        .iter()
        .filter_map(|&id| {
            let card = state.card(id)?;
            (card.zone == Zone::Hand && card.owner == payer && card.known_to.contains(&payer))
                .then_some(card.reference())
        })
        .collect();
    if state.rules_profile().edition() == crate::game::rules_profile::RulesEdition::StateAuthority {
        candidates.sort_unstable();
    }
    candidates
}

fn ward_sacrifice_candidates(
    state: &State,
    catalog: &Catalog,
    payer: SeatId,
    cost: WardPaymentCost,
) -> Result<(u16, Vec<ObjectRef>), Error> {
    let (count, scope) = match cost {
        WardPaymentCost::SacrificePermanent => (1, None),
        WardPaymentCost::Sacrifice { scope } => (scope.count(), Some(scope)),
        _ => return Err(invalid("Ward cost is not a sacrifice")),
    };
    let mut candidates = Vec::new();
    let frame = crate::game::layers::CharacteristicRead::new(state, catalog);
    for &id in state.objects_in(payer, Zone::Battlefield) {
        let Some(card) = state.card(id) else { continue };
        if card.zone != Zone::Battlefield || card.controller != payer || card.phased_out {
            continue;
        }
        let reference = card.reference();
        let eligible = match (scope, frame.current(reference)?) {
            (None, _) => true,
            (Some(WardSacrificeScope::Creature), Some(facts)) => facts.has_type(CardType::Creature),
            (Some(WardSacrificeScope::FoodArtifact), Some(facts)) => {
                facts.subtypes.iter().any(|subtype| subtype.eq_ignore_ascii_case("food"))
            }
            (Some(WardSacrificeScope::PositiveManaValue), Some(facts)) => {
                facts.mana_value.is_some_and(|value| value > 0)
            }
            (Some(WardSacrificeScope::ThreeNonlandPermanents), Some(facts)) => !facts.has_type(CardType::Land),
            (Some(_), None) => false,
        };
        if eligible {
            candidates.push(reference);
        }
    }
    Ok((count, candidates))
}

fn check_ward_object_slots(selection: &Selection, slot: &str) -> Result<(), Error> {
    if selection.choices.iter().any(|input| input.slot != WARD_ANSWER && input.slot != slot)
        || selection.choices.iter().filter(|input| input.slot == slot).count() > 1
    {
        return Err(invalid("Ward received an unoffered or repeated payment slot"));
    }
    Ok(())
}

fn read_ward_objects(
    selection: &Selection,
    slot_id: &str,
    expected_count: usize,
    candidates: &[ObjectRef],
    detail: &str,
) -> Result<Vec<ObjectRef>, Error> {
    let values = choice_values(selection, slot_id);
    if values.len() != expected_count {
        return Err(invalid(detail));
    }
    let mut seen = BTreeSet::new();
    let mut chosen = Vec::with_capacity(expected_count);
    for value in values {
        let ChoiceValue::CostObject { object } = value else {
            return Err(invalid(detail));
        };
        if !seen.insert(object.id) || !candidates.contains(object) {
            return Err(invalid(detail));
        }
        chosen.push(*object);
    }
    Ok(chosen)
}

fn ward_discard_slot(candidates: Vec<ObjectRef>, count: u16) -> ChoiceSlot {
    ChoiceSlot {
        id: WARD_DISCARD.into(), min: count, max: count,
        options: candidates.into_iter().map(|object| ChoiceValue::CostObject { object }).collect(),
    }
}

fn ward_evidence_candidates(
    state: &State, catalog: &Catalog, payer: SeatId,
) -> Result<Vec<(ObjectRef, u32)>, Error> {
    let mut candidates = Vec::new();
    for &id in state.objects_in(payer, Zone::Graveyard) {
        let card = state.card(id).ok_or_else(|| invalid("Ward graveyard member disappeared"))?;
        if card.owner == payer && card.zone == Zone::Graveyard
            && card.kind == crate::game::state::ObjectKind::Card
        {
            let object = card.reference();
            let mana_value = crate::game::layers::predicates::mana_value_of(state, catalog, object)?
                .ok_or_else(|| invalid("Ward evidence object lacks a mana value"))?;
            candidates.push((object, mana_value));
        }
    }
    Ok(candidates)
}

fn ward_evidence_selection(
    selection: &Selection,
    candidates: &[(ObjectRef, u32)],
    minimum: u16,
) -> Result<Vec<ObjectRef>, Error> {
    check_ward_object_slots(selection, WARD_EVIDENCE)?;
    let mut chosen = Vec::new();
    let mut total = 0u64;
    for choice in choice_values(selection, WARD_EVIDENCE) {
        let ChoiceValue::CostObject { object } = choice else {
            return Err(invalid("Ward evidence requires cards from the payer's graveyard"));
        };
        let mana_value = candidates.iter().find_map(|(candidate, value)| (*candidate == *object).then_some(*value))
            .ok_or_else(|| invalid("Ward evidence requires cards from the payer's graveyard"))?;
        if chosen.contains(object) {
            return Err(invalid("Ward evidence cannot repeat a card"));
        }
        total += u64::from(mana_value);
        chosen.push(*object);
    }
    if total < u64::from(minimum) {
        return Err(invalid("Ward evidence does not meet the minimum total mana value"));
    }
    Ok(chosen)
}

#[allow(dead_code)]
pub(crate) fn ward_payment_slots(
    state: &State,
    catalog: &Catalog,
    request: &WardPaymentRequest,
) -> Result<Vec<ChoiceSlot>, Error> {
    validate_ward_request(state, request)?;
    match request.cost {
        WardPaymentCost::Mana { mana, snow } => {
            if snow > 0 && catalog.schema_version() < 6 {
                return Ok(vec![ward_answer_slot(false)]);
            }
            ward_mana_window(state, catalog, request, &mana, snow, |payment| {
                let payable = payment.payable();
                let mut slots = vec![ward_answer_slot(payable)];
                if payable {
                    slots.extend(payment.slots()?);
                }
                Ok(slots)
            })
        }
        WardPaymentCost::PayLife { amount } => {
            let payable = can_pay_life_with_catalog(state, catalog, request.payer, amount).map_err(Error::from)?;
            Ok(vec![ward_answer_slot(payable)])
        }
        WardPaymentCost::CollectEvidence { minimum } => {
            let candidates = ward_evidence_candidates(state, catalog, request.payer)?;
            let payable = candidates.iter().map(|(_, mv)| u64::from(*mv)).sum::<u64>() >= u64::from(minimum);
            let mut slots = vec![ward_answer_slot(payable)];
            if payable {
                let max = u16::try_from(candidates.len()).map_err(|_| invalid("Ward evidence domain exceeds its bound"))?;
                slots.push(ChoiceSlot {
                    id: WARD_EVIDENCE.into(), min: 1, max,
                    options: candidates.into_iter().map(|(object, _)| ChoiceValue::CostObject { object }).collect(),
                });
            }
            Ok(slots)
        }
        WardPaymentCost::DiscardOrGeneric { generic } => {
            let mut answer = ward_answer_slot(false);
            let hand = ward_discard_candidates(state, request.payer);
            let discard = !hand.is_empty();
            if discard {
                answer.options.push(ChoiceValue::Option { id: WARD_PAY_DISCARD.into() });
            }
            let mana = ward_alternative_mana(generic);
            ward_mana_window(state, catalog, request, &mana, 0, |payment| {
                let pay_mana = payment.payable();
                if pay_mana {
                    answer.options.push(ChoiceValue::Option { id: WARD_PAY_MANA.into() });
                }
                let mut slots = vec![answer];
                if discard { slots.push(ward_discard_slot(hand, 1)); }
                if pay_mana { slots.extend(payment.slots()?); }
                Ok(slots)
            })
        }
        WardPaymentCost::DiscardRandom => {
            Ok(vec![ward_answer_slot(!ward_discard_candidates(state, request.payer).is_empty())])
        }
        WardPaymentCost::Discard { count } => {
            let candidates = ward_discard_candidates(state, request.payer);
            let payable = candidates.len() >= usize::from(count);
            let mut slots = vec![ward_answer_slot(payable)];
            if payable {
                slots.push(ward_discard_slot(candidates, count));
            }
            Ok(slots)
        }
        WardPaymentCost::SacrificePermanent | WardPaymentCost::Sacrifice { .. } => {
            let (count, candidates) = ward_sacrifice_candidates(state, catalog, request.payer, request.cost)?;
            let payable = candidates.len() >= usize::from(count);
            let mut slots = vec![ward_answer_slot(payable)];
            if payable {
                slots.push(ChoiceSlot {
                    id: WARD_SACRIFICE.into(),
                    min: count,
                    max: count,
                    options: candidates
                        .into_iter()
                        .map(|object| ChoiceValue::CostObject { object })
                        .collect(),
                });
            }
            Ok(slots)
        }
    }
}

#[allow(dead_code)]
pub(crate) fn ward_payment_quote(
    state: &State,
    catalog: &Catalog,
    request: &WardPaymentRequest,
    prefix: &Selection,
) -> Result<PaymentQuote, Error> {
    validate_ward_request(state, request)?;
    let slots = ward_payment_slots(state, catalog, request)?;
    match ward_answer(prefix, request.cost)? {
        Some(WardAnswer::Decline) => {
            ensure_only_ward_answer_slot(prefix, "Declining Ward cannot submit a payment")?;
            Ok(PaymentQuote {
                updates: Vec::new(),
                next: Vec::new(),
                can_finish: true,
                price: None,
            })
        }
        Some(WardAnswer::Pay(cost)) => match cost {
            WardPaymentCost::Mana { mana, snow } => {
                if snow > 0 && catalog.schema_version() < 6 {
                    return Err(invalid("Ward snow payment requires schema version 6"));
                }
                if prefix.choices.iter().any(|input| input.slot == WARD_DISCARD) {
                    return Err(invalid("Ward mana payment cannot also choose a discard"));
                }
                ward_mana_window(state, catalog, request, &mana, snow, |payment| {
                    if !payment.payable() {
                        return Err(invalid("The Ward mana cost cannot be paid now"));
                    }
                    payment.quote(prefix, &payment.slots()?, Vec::new(), true)
                })
            }
            WardPaymentCost::PayLife { amount } => {
                ensure_only_ward_answer_slot(
                    prefix,
                    "Ward life payment does not accept extra choices",
                )?;
                if !can_pay_life_with_catalog(state, catalog, request.payer, amount).map_err(Error::from)? {
                    return Err(invalid("Insufficient life to pay the Ward cost"));
                }
                Ok(PaymentQuote {
                    updates: Vec::new(),
                    next: Vec::new(),
                    can_finish: true,
                    price: None,
                })
            }
            WardPaymentCost::CollectEvidence { minimum } => {
                let next: Vec<_> = slots.into_iter().filter(|slot| slot.id == WARD_EVIDENCE).collect();
                if next.is_empty() {
                    return Err(invalid("Ward evidence cost cannot be paid"));
                }
                check_ward_object_slots(prefix, WARD_EVIDENCE)?;
                if choice_values(prefix, WARD_EVIDENCE).is_empty() {
                    return Ok(PaymentQuote { updates:Vec::new(), next, can_finish:false, price:None });
                }
                let candidates = ward_evidence_candidates(state, catalog, request.payer)?;
                ward_evidence_selection(prefix, &candidates, minimum)?;
                Ok(PaymentQuote { updates:Vec::new(), next:Vec::new(), can_finish:true, price:None })
            }
            WardPaymentCost::DiscardOrGeneric { .. } => Err(invalid("Ward alternative was not bound")),
            WardPaymentCost::DiscardRandom => {
                ensure_only_ward_answer_slot(prefix, "Random discard does not accept object choices")?;
                if ward_discard_candidates(state, request.payer).is_empty() {
                    return Err(invalid("Ward requires one card in hand to discard at random"));
                }
                Ok(PaymentQuote { updates: Vec::new(), next: Vec::new(), can_finish: true, price: None })
            }
            WardPaymentCost::Discard { count } => {
                check_ward_object_slots(prefix, WARD_DISCARD)?;
                let candidates = ward_discard_candidates(state, request.payer);
                if candidates.len() < usize::from(count) {
                    return Err(invalid("Insufficient cards in hand to pay the Ward discard cost"));
                }
                let chosen = choice_values(prefix, WARD_DISCARD);
                if !chosen.is_empty() {
                    read_ward_objects(
                        prefix,
                        WARD_DISCARD,
                        usize::from(count),
                        &candidates,
                        "Select distinct cards from hand to discard for Ward",
                    )?;
                    Ok(PaymentQuote {
                        updates: Vec::new(),
                        next: Vec::new(),
                        can_finish: true,
                        price: None,
                    })
                } else {
                    Ok(PaymentQuote {
                        updates: Vec::new(),
                        next: slots
                            .into_iter()
                            .filter(|slot| slot.id == WARD_DISCARD)
                            .collect(),
                        can_finish: false,
                        price: None,
                    })
                }
            }
            WardPaymentCost::SacrificePermanent | WardPaymentCost::Sacrifice { .. } => {
                check_ward_object_slots(prefix, WARD_SACRIFICE)?;
                let (count, candidates) = ward_sacrifice_candidates(state, catalog, request.payer, request.cost)?;
                if candidates.len() < usize::from(count) {
                    return Err(invalid("Insufficient qualifying permanents to sacrifice for Ward"));
                }
                let chosen = choice_values(prefix, WARD_SACRIFICE);
                if !chosen.is_empty() {
                    read_ward_objects(
                        prefix,
                        WARD_SACRIFICE,
                        usize::from(count),
                        &candidates,
                        "Select qualifying controlled permanents to sacrifice for Ward",
                    )?;
                    Ok(PaymentQuote {
                        updates: Vec::new(),
                        next: Vec::new(),
                        can_finish: true,
                        price: None,
                    })
                } else {
                    Ok(PaymentQuote {
                        updates: Vec::new(),
                        next: slots
                            .into_iter()
                            .filter(|slot| slot.id == WARD_SACRIFICE)
                            .collect(),
                        can_finish: false,
                        price: None,
                    })
                }
            }
        },
        None => {
            if !prefix.choices.is_empty() {
                return Err(invalid("Choose whether to pay Ward before selecting payment"));
            }
            let answer = slots
                .into_iter()
                .filter(|slot| slot.id == WARD_ANSWER)
                .collect();
            Ok(PaymentQuote {
                updates: Vec::new(),
                next: answer,
                can_finish: false,
                price: None,
            })
        }
    }
}

#[allow(dead_code)]
pub(crate) fn commit_ward_payment(
    state: &mut State,
    catalog: &Catalog,
    request: &WardPaymentRequest,
    selection: &Selection,
) -> Result<WardPaymentAnswer, Error> {
    let (ability_opt, cause) = validate_ward_request(state, request)?;
    match ward_answer(selection, request.cost)? {
        Some(WardAnswer::Decline) => {
            ensure_only_ward_answer_slot(selection, "Declining Ward cannot submit a payment")?;
            Ok(WardPaymentAnswer::Declined)
        }
        Some(WardAnswer::Pay(cost)) => match cost {
            WardPaymentCost::Mana { mana, snow } => {
                if snow > 0 && catalog.schema_version() < 6 {
                    return Err(invalid("Ward snow payment requires schema version 6"));
                }
                if selection.choices.iter().any(|input| input.slot == WARD_DISCARD) {
                    return Err(invalid("Ward mana payment cannot also choose a discard"));
                }
                let plan = ward_mana_window(state, catalog, request, &mana, snow, |payment| {
                    if !payment.payable() {
                        return Err(invalid("The Ward mana cost cannot be paid now"));
                    }
                    payment.plan(selection)
                })?;
                state.clear_mana_reversibility(request.payer)?;
                let spent = commit_payment(state, catalog, request.payer, plan)?;
                Ok(WardPaymentAnswer::PaidMana(spent))
            }
            WardPaymentCost::PayLife { amount } => {
                ensure_only_ward_answer_slot(
                    selection,
                    "Ward life payment does not accept extra choices",
                )?;
                if !can_pay_life_with_catalog(state, catalog, request.payer, amount).map_err(Error::from)? {
                    return Err(invalid("Insufficient life to pay the Ward cost"));
                }
                let source = crate::game::events::damage_source_for_resolution(
                    state, catalog, request.ward_source, None,
                ).map_err(Error::from)?;
                let event =
                    pay_life_with_event(state, catalog, request.payer, amount, source, cause)
                        .map_err(Error::from)?;
                Ok(WardPaymentAnswer::PaidLife { amount, event })
            }
            WardPaymentCost::CollectEvidence { minimum } => {
                let ability = ability_opt.ok_or_else(|| invalid("Ward evidence lacks an ability identifier"))?;
                let candidates = ward_evidence_candidates(state, catalog, request.payer)?;
                let chosen = ward_evidence_selection(selection, &candidates, minimum)?;
                let mut proposals = Vec::with_capacity(chosen.len());
                for (index, object) in chosen.into_iter().enumerate() {
                    let occurrence = u16::try_from(index).map_err(|_| invalid("Ward evidence exceeds its bound"))?;
                    proposals.push((
                        ZoneProposal::for_object(state, object, Zone::Exile, None).map_err(Error::from)?,
                        DepartureCause::SelectedPaidCost {
                            payer:request.payer, ability:ability.clone(), cost_slot:CostSlotId::SOURCE,
                            occurrence, operation:PaidDepartureKind::Exile,
                        },
                        DepartureDemand::default(),
                    ));
                }
                let arrivals = move_zones_for_cost(state, catalog, proposals).map_err(Error::from)?;
                Ok(WardPaymentAnswer::CollectedEvidence { events: arrivals.into_iter().map(|arrival| arrival.event).collect() })
            }
            WardPaymentCost::DiscardOrGeneric { .. } => Err(invalid("Ward alternative was not bound")),
            cost @ (WardPaymentCost::Discard { .. } | WardPaymentCost::DiscardRandom) => {
                let ability = ability_opt
                    .filter(|s| !s.is_empty())
                    .ok_or_else(|| invalid("Ward discard trigger lacks an ability identifier"))?;
                let candidates = ward_discard_candidates(state, request.payer);
                let chosen = if let WardPaymentCost::Discard { count } = cost {
                    check_ward_object_slots(selection, WARD_DISCARD)?;
                    read_ward_objects(
                        selection, WARD_DISCARD, usize::from(count), &candidates,
                        "Select distinct cards from hand to discard for Ward",
                    )?
                } else {
                    ensure_only_ward_answer_slot(selection, "Random discard does not accept object choices")?;
                    let index = match candidates.len() {
                        0 => return Err(invalid("Ward requires one card in hand to discard at random")),
                        1 => 0,
                        count => state.random_below(Some("discard-random"), count as u64)
                            .map_err(Error::from)? as usize,
                    };
                    vec![candidates[index]]
                };
                let count = chosen.len();
                let mut proposals = Vec::with_capacity(chosen.len());
                for object in chosen {
                    let movement = ZoneProposal::for_object(state, object, Zone::Graveyard, None)
                        .and_then(|proposal| proposal.with_discard_actor(request.payer))
                        .map_err(Error::from)?;
                    proposals.push((
                        movement,
                        DepartureCause::PaidCost {
                            payer: request.payer,
                            ability: ability.clone(),
                            cost_slot: CostSlotId::SOURCE,
                            operation: PaidDepartureKind::Discard,
                        },
                        DepartureDemand::default(),
                    ));
                }
                let arrivals =
                    move_zones_for_cost(state, catalog, proposals).map_err(Error::from)?;
                if arrivals.len() != count {
                    return Err(invalid(
                        "Ward discard did not retain each discarded card",
                    ));
                }
                publish_effect_discard(
                    state,
                    catalog,
                    request.payer,
                    request.payer,
                    &arrivals,
                    cause,
                )
                .map_err(Error::from)?;
                Ok(WardPaymentAnswer::Discarded {
                    events: arrivals.into_iter().map(|arrival| arrival.event).collect(),
                })
            }
            WardPaymentCost::SacrificePermanent | WardPaymentCost::Sacrifice { .. } => {
                check_ward_object_slots(selection, WARD_SACRIFICE)?;
                let ability = ability_opt
                    .filter(|s| !s.is_empty())
                    .ok_or_else(|| invalid("Ward sacrifice trigger lacks an ability identifier"))?;
                let (count, candidates) = ward_sacrifice_candidates(state, catalog, request.payer, request.cost)?;
                let chosen = read_ward_objects(
                    selection, WARD_SACRIFICE, usize::from(count), &candidates,
                    "Select qualifying controlled permanents to sacrifice for Ward",
                )?;
                let mut proposals = Vec::with_capacity(chosen.len());
                for object in chosen {
                    proposals.push((
                        ZoneProposal::for_object(state, object, Zone::Graveyard, None).map_err(Error::from)?,
                        DepartureCause::PaidCost {
                            payer: request.payer,
                            ability: ability.clone(),
                            cost_slot: CostSlotId::SOURCE,
                            operation: PaidDepartureKind::Sacrifice,
                        },
                        DepartureDemand::default(),
                    ));
                }
                let arrivals = move_zones_for_cost(state, catalog, proposals).map_err(Error::from)?;
                if arrivals.len() != usize::from(count) {
                    return Err(invalid("Ward sacrifice lost a paid departure receipt"));
                }
                Ok(WardPaymentAnswer::Sacrificed {
                    events: arrivals.into_iter().map(|arrival| arrival.event).collect(),
                })
            }
        },
        None => Err(invalid("Choose whether to pay the Ward cost")),
    }
}

/// Result of opening a CR 702.21a Ward payment prompt for `scheduler/`.
#[allow(dead_code)]
#[derive(Clone, Debug, Eq, PartialEq)]
pub(crate) struct WardPaymentOffer {
    pub(crate) request: WardPaymentRequest,
    pub(crate) slots: Vec<ChoiceSlot>,
}

/// Typed outcome returned by `submit_ward_payment` so `scheduler/` can either
/// finish resolving the Ward trigger or counter the targeted spell (CR 702.21a).
#[allow(dead_code)]
#[derive(Debug)]
pub(crate) enum WardResolutionOutcome {
    Paid(WardPaymentAnswer),
    CounterSpell { target_spell: StackId },
}

/// Open a CR 702.21a Ward payment choice for the current top-of-stack trigger.
#[allow(dead_code)]
pub(crate) fn open_ward_payment(
    state: &State,
    catalog: &Catalog,
    request: WardPaymentRequest,
) -> Result<WardPaymentOffer, Error> {
    let mut slots = ward_payment_slots(state, catalog, &request)?;
    // The declaration carries the union of payable branches. Only the
    // answer is mandatory in every branch. Quoting and committing the
    // chosen payment still enforce that branch's exact requirements.
    for slot in &mut slots {
        if slot.id != WARD_ANSWER {
            slot.min = 0;
        }
    }
    Ok(WardPaymentOffer { request, slots })
}

/// Quote a partial or complete Ward payment selection without mutating `state`.
#[allow(dead_code)]
pub(crate) fn quote_ward_payment(
    state: &State,
    catalog: &Catalog,
    request: &WardPaymentRequest,
    prefix: &Selection,
) -> Result<PaymentQuote, Error> {
    ward_payment_quote(state, catalog, request, prefix)
}

/// Commit a Ward payment selection and return whether the cost was paid or the
/// targeted spell must be countered (CR 702.21a).
///
/// Request validation and payment planning run before any mutation, so illegal
/// or underpaid selections leave `state` unchanged.
#[allow(dead_code)]
pub(crate) fn submit_ward_payment(
    state: &mut State,
    catalog: &Catalog,
    request: &WardPaymentRequest,
    selection: &Selection,
) -> Result<WardResolutionOutcome, Error> {
    match commit_ward_payment(state, catalog, request, selection)? {
        WardPaymentAnswer::Declined => Ok(WardResolutionOutcome::CounterSpell {
            target_spell: request.target_spell,
        }),
        paid => Ok(WardResolutionOutcome::Paid(paid)),
    }
}

#[cfg(test)]
mod tests {
    use super::super::targets::{WardCost, WardTriggerCandidate, ward_trigger_candidates};
    use super::*;
    use crate::game::artifacts::{
        AbilityKind, CardDefinition, CardProvenance, CardType, ManaColor, fixture_ability,
        fixture_catalog_v6,
    };
    use crate::game::events::TriggerContext;
    use crate::game::scheduler::{ProgramRef, StackKind, StackObject};
    use crate::game::state::{FaceDownForm, Fixture, FixtureCard, FixturePlayer, GameConfig};
    use crate::game::wire::ChoiceInput;

    const CREATURE_ID: &str = "40000000-0000-0000-0000-000000000001";
    const SPELL_ID: &str = "40000000-0000-0000-0000-000000000002";

    fn ward_fixture_card(id: &str, name: &str, card_types: Vec<CardType>) -> CardDefinition {
        let pin = "2".repeat(64);
        let is_creature = card_types.contains(&CardType::Creature);
        CardDefinition {
            layout: Default::default(),
            secondary_face: None,
            id: id.into(),
            name: name.into(),
            card_types,
            world: false,
            legendary: false,
            snow: false,
            basic: false,
            token: false,
            subtypes: Vec::new(),
            power: is_creature.then_some(2),
            toughness: is_creature.then_some(2),
            keywords: Vec::new(),
            colors: vec![ManaColor::Green],
            color_identity: vec![ManaColor::Green],
            mana_cost: Some(ManaCost {
                generic: 1,
                colored: [0, 0, 0, 0, 1, 0],
            }),
            aura_enchant: None,
            abilities: vec![fixture_ability(
                format!("{id}:spell"),
                AbilityKind::Spell,
                Vec::new(),
                if is_creature {
                    Vec::new()
                } else {
                    vec![Operation::GainLife { amount: 1 }]
                },
            )],
            source: CardProvenance {
                oracle_source_hash: pin.clone(),
                rulings_source_hash: pin.clone(),
                card_program_fingerprint: pin,
                commander_legal: true,
            },
                saga_final_chapter: None,
        }
    }

    fn setup_disguise_ward_state(
        mana_for_caster: ManaPool,
    ) -> (Catalog, State, ObjectRef, WardPaymentRequest) {
        let catalog = fixture_catalog_v6(vec![
            ward_fixture_card(CREATURE_ID, "Disguised", vec![CardType::Creature]),
            ward_fixture_card(SPELL_ID, "Bolt", vec![CardType::Instant]),
        ])
        .unwrap();
        let mut state = State::from_fixture(
            &catalog,
            Fixture {
                game_id: "ward-facade".into(),
                seed: 7,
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
                cards: vec![
                    FixtureCard {
                        definition: CREATURE_ID.into(),
                        owner: SeatId(1),
                        controller: SeatId(1),
                        zone: Zone::Hand,
                        tapped: false,
                        commander: false,
                    },
                    FixtureCard {
                        definition: SPELL_ID.into(),
                        owner: SeatId(0),
                        controller: SeatId(0),
                        zone: Zone::Hand,
                        tapped: false,
                        commander: false,
                    },
                ],
            },
        )
        .unwrap();
        let ward_hand_id = state.objects_in(SeatId(1), Zone::Hand)[0];
        let ward_hand_ref = state.card(ward_hand_id).unwrap().reference();
        let ward_ref = state
            .move_object(ward_hand_ref, Zone::Battlefield, Some(SeatId(1)))
            .unwrap();
        let ward_two = ManaCost {
            generic: 2,
            colored: [0; 6],
        };
        state
            .install_face_down_form(&catalog, ward_ref, FaceDownForm::Disguise, Some(ward_two))
            .unwrap();
        let spell_hand_id = state.objects_in(SeatId(0), Zone::Hand)[0];
        let spell_hand_ref = state.card(spell_hand_id).unwrap().reference();
        let spell_ref = state
            .move_object(spell_hand_ref, Zone::Stack, Some(SeatId(0)))
            .unwrap();
        state.scheduler.stack.push(StackEntry {
            id: StackId(1),
            trigger_context: TriggerContext::None,
            trigger_source_damage: None,
            trigger_occurrence: None,
            public_announcement: None,
            paid_cost: None,
            action_announcement: None,
            note: None,
            previous_effect_result: None,
            triggered_modes: Vec::new(),
            triggered_target_groups: Vec::new(),
            triggered_damage_shares: Vec::new(),
            trigger_declaration: None,
            counter_target_snapshot: None,
            is_copy: false,
            ward_payment: None,
            reflexive_body: Vec::new(),
            reflexive_paid_x: None,
            object: StackObject {
                controller: SeatId(0),
                kind: StackKind::Spell,
                source: Some(spell_ref),
                program: ProgramRef {
                    card: SPELL_ID.into(),
                    ability: Some(format!("{SPELL_ID}:spell")),
                },
                targets: vec![Target::Object { object: ward_ref }],
            },
            instruction: 0,
            targets_checked: false,
        });
        state.scheduler.stack.push(StackEntry {
            id: StackId(2),
            trigger_context: TriggerContext::Ward { against: StackId(1), actor: SeatId(0) },
            trigger_source_damage: None,
            trigger_occurrence: None,
            public_announcement: None,
            paid_cost: None,
            action_announcement: None,
            note: None,
            previous_effect_result: None,
            triggered_modes: Vec::new(),
            triggered_target_groups: Vec::new(),
            triggered_damage_shares: Vec::new(),
            trigger_declaration: None,
            counter_target_snapshot: None,
            is_copy: false,
            ward_payment: Some(WardPaymentCost::Mana { mana: ward_two, snow: 0 }),
            reflexive_body: Vec::new(),
            reflexive_paid_x: None,
            object: StackObject {
                controller: SeatId(1),
                kind: StackKind::TriggeredAbility,
                source: Some(ward_ref),
                program: ProgramRef {
                    card: CREATURE_ID.into(),
                    ability: Some(format!("{CREATURE_ID}:ward")),
                },
                targets: Vec::new(),
            },
            instruction: 0,
            targets_checked: true,
        });
        state.set_mana(SeatId(0), mana_for_caster).unwrap();

        let candidates = ward_trigger_candidates(
            &state,
            &catalog,
            SeatId(0),
            &[Target::Object { object: ward_ref }],
        );
        assert_eq!(
            candidates,
            vec![WardTriggerCandidate {
                permanent: ward_ref,
                controller: SeatId(1),
                cost: WardCost::Mana(ward_two),
            }]
        );
        let request = WardPaymentRequest {
            resolving: StackId(2),
            target_spell: StackId(1),
            payer: SeatId(0),
            ward_source: ward_ref,
            cost: candidates[0].cost.into(),
        };
        (catalog, state, ward_ref, request)
    }

    fn answer_selection(answer: &str) -> Selection {
        Selection {
            choices: vec![ChoiceInput {
                slot: WARD_ANSWER.into(),
                values: vec![ChoiceValue::Option { id: answer.into() }],
            }],
        }
    }

    #[test]
    fn ward_facade_pays_two_quotes_and_rejects_extra_slots_on_decline() {
        let (catalog, mut state, _ward_ref, request) =
            setup_disguise_ward_state([0, 0, 0, 0, 0, 2]);
        let offer = open_ward_payment(&state, &catalog, request.clone()).unwrap();
        let answer_slot = offer
            .slots
            .iter()
            .find(|slot| slot.id == WARD_ANSWER)
            .expect("ward_payment slot offered");
        assert!(answer_slot.options.contains(&ChoiceValue::Option {
            id: DECLINE.into(),
        }));
        assert!(answer_slot.options.contains(&ChoiceValue::Option {
            id: PAY.into(),
        }));

        let empty = Selection {
            choices: Vec::new(),
        };
        let initial_quote = quote_ward_payment(&state, &catalog, &request, &empty).unwrap();
        assert!(!initial_quote.can_finish);
        assert_eq!(initial_quote.next.len(), 1);
        assert_eq!(initial_quote.next[0].id, WARD_ANSWER);

        let pay_quote =
            quote_ward_payment(&state, &catalog, &request, &answer_selection(PAY)).unwrap();
        assert!(pay_quote.can_finish);

        // Illegal extra slot alongside decline fails without mutating state.
        let before = serde_json::to_vec(&state).unwrap();
        let bad_decline = Selection {
            choices: vec![
                ChoiceInput {
                    slot: WARD_ANSWER.into(),
                    values: vec![ChoiceValue::Option { id: DECLINE.into() }],
                },
                ChoiceInput {
                    slot: "payment".into(),
                    values: vec![ChoiceValue::Option { id: "auto".into() }],
                },
            ],
        };
        assert_eq!(
            submit_ward_payment(&mut state, &catalog, &request, &bad_decline)
                .unwrap_err()
                .code,
            ErrorCode::InvalidSelection
        );
        assert_eq!(serde_json::to_vec(&state).unwrap(), before);

        // Paying {2} spends the pool and returns PaidMana([0, 0, 0, 0, 0, 2]).
        match submit_ward_payment(&mut state, &catalog, &request, &answer_selection(PAY)).unwrap() {
            WardResolutionOutcome::Paid(WardPaymentAnswer::PaidMana(spent)) => {
                assert_eq!(spent, [0, 0, 0, 0, 0, 2]);
            }
            _ => panic!("expected WardResolutionOutcome::Paid(PaidMana)"),
        }
        assert_eq!(state.player(SeatId(0)).unwrap().mana, [0; 6]);
    }

    #[test]
    fn ward_facade_rejects_underpaid_and_counters_on_decline_without_mutating_state() {
        let (catalog, mut state, _ward_ref, request) =
            setup_disguise_ward_state([0, 0, 0, 0, 0, 1]);
        let slots = ward_payment_slots(&state, &catalog, &request).unwrap();
        assert_eq!(slots.len(), 1);
        assert_eq!(
            slots[0].options,
            vec![ChoiceValue::Option { id: DECLINE.into() }]
        );

        let before = serde_json::to_vec(&state).unwrap();
        assert_eq!(
            quote_ward_payment(&state, &catalog, &request, &answer_selection(PAY))
                .unwrap_err()
                .code,
            ErrorCode::InvalidSelection
        );
        assert_eq!(
            submit_ward_payment(&mut state, &catalog, &request, &answer_selection(PAY))
                .unwrap_err()
                .code,
            ErrorCode::InvalidSelection
        );
        assert_eq!(serde_json::to_vec(&state).unwrap(), before);

        let decline_quote =
            quote_ward_payment(&state, &catalog, &request, &answer_selection(DECLINE)).unwrap();
        assert!(decline_quote.can_finish);
        assert!(decline_quote.next.is_empty());

        match submit_ward_payment(&mut state, &catalog, &request, &answer_selection(DECLINE))
            .unwrap()
        {
            WardResolutionOutcome::CounterSpell { target_spell } => {
                assert_eq!(target_spell, StackId(1));
            }
            WardResolutionOutcome::Paid(_) => {
                panic!("expected WardResolutionOutcome::CounterSpell")
            }
        }
        assert_eq!(state.player(SeatId(0)).unwrap().mana, [0, 0, 0, 0, 0, 1]);
    }
}
