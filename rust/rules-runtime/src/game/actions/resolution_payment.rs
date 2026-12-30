//! Mandatory answering of a private, native resolution-time mana request.

use super::activation::commit_payment;
use super::funding;
use super::payment::{PaymentQuote, PaymentWindow, Price};
use super::resources::SpendScope;
use super::{choice_values, live_player};
use crate::game::artifacts::{Catalog, ManaCost};
use crate::game::scheduler::stack;
use crate::game::state::{ManaPool, SeatId, StackId, State};
use crate::game::wire::{ChoiceSlot, ChoiceValue, Error, ErrorCode, Selection};
use serde::{Deserialize, Serialize};

const ANSWER: &str = "resolution_payment";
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
}

pub(crate) enum ResolutionPaymentAnswer {
    Declined,
    Paid(ManaPool),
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
    validate_resolving(state, request)?;
    with_window(state, catalog, request, |payment| {
        let payable = payment.payable();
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
    validate_resolving(state, request)?;
    match answer(prefix)? {
        Some(DECLINE) => {
            if prefix.choices.iter().any(|input| input.slot != ANSWER) {
                return Err(invalid("Declining cannot submit a mana payment"));
            }
            Ok(PaymentQuote {
                updates: Vec::new(),
                next: Vec::new(),
                can_finish: true,
                price: None,
            })
        }
        Some(PAY) => with_window(state, catalog, request, |payment| {
            if !payment.payable() {
                return Err(invalid("The resolving price cannot be paid now"));
            }
            payment.quote(prefix, &payment.slots()?, Vec::new(), true)
        }),
        Some(_) => Err(invalid("The resolving price cannot be paid now")),
        None => {
            if !prefix.choices.is_empty() {
                return Err(invalid("Choose whether to pay before selecting funding"));
            }
            let payable = with_window(state, catalog, request, |window| Ok(window.payable()))?;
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
    validate_resolving(state, request)?;
    match answer(selection)? {
        Some(DECLINE) if selection.choices.iter().all(|input| input.slot == ANSWER) => {
            Ok(ResolutionPaymentAnswer::Declined)
        }
        Some(PAY) => {
            let plan = with_window(state, catalog, request, |payment| payment.plan(selection))?;
            state.clear_mana_reversibility(request.payer)?;
            let spent = commit_payment(state, catalog, request.payer, plan)?;
            Ok(ResolutionPaymentAnswer::Paid(spent))
        }
        _ => Err(invalid("Choose whether to pay the resolving price")),
    }
}

fn with_window<R>(
    state: &State,
    catalog: &Catalog,
    request: &ResolutionManaRequest,
    read: impl FnOnce(PaymentWindow<'_>) -> Result<R, Error>,
) -> Result<R, Error> {
    let player = live_player(state, request.payer)?;
    let sources = funding::discover(state, catalog, player)?;
    let payment = PaymentWindow::with_scope(
        player.mana,
        state.restricted_mana_pool(request.payer)?,
        SpendScope::Other,
        Price::new(&request.price, 0),
        &sources,
        None,
        false,
    )?;
    read(payment)
}

fn answer(selection: &Selection) -> Result<Option<&str>, Error> {
    match choice_values(selection, ANSWER) {
        [] => Ok(None),
        [ChoiceValue::Option { id }] if id == PAY || id == DECLINE => Ok(Some(id)),
        _ => Err(invalid("Resolution accepts one offered payment answer")),
    }
}

fn validate_resolving(state: &State, request: &ResolutionManaRequest) -> Result<(), Error> {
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
                    && matches!(entry.object.kind, crate::game::scheduler::StackKind::Spell)
            })
            .map(|entry| entry.object.controller)
    } else {
        Some(top.object.controller)
    };
    if payer != Some(request.payer) {
        return Err(invalid(
            "Resolution payment belongs to a different live payer",
        ));
    }
    Ok(())
}

fn invalid(detail: &str) -> Error {
    Error::new(ErrorCode::InvalidSelection, detail)
}
