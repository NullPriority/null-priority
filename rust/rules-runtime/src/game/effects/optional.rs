//! Resume a closed yes/no instruction or optional resolution mana payment
//! using the ordinary effect cursor and shared anchor validation.

use super::{
    EffectProgress, InstructionOutcome, bindings, cause, completed, effect_error, execute_v4_path,
    invalid_state, path,
};
use crate::game::actions::{self, PaymentQuote, ResolutionManaRequest, ResolutionPaymentAnswer};
use crate::game::artifacts::instruction::Operation;
use crate::game::artifacts::instruction_path::{InstructionBranch, InstructionPath};
use crate::game::artifacts::recipient::OptionalControlled;
use crate::game::artifacts::{Catalog, ManaCost, RecipientRef};
use crate::game::events;
use crate::game::scheduler::StackEntry;
use crate::game::state::{ManaPool, SeatId, StackId, State};
use crate::game::wire::{ChoiceSlot, Error, ErrorCode, Selection};
use serde::{Deserialize, Serialize};

/// The scheduler's existing scoped choice decoder supplies this closed reply.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub(crate) enum OptionalAnswer {
    Apply,
    Decline,
}

/// Outcome of committing an `OfferOptionalManaPayment` decision.
#[allow(dead_code)]
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub(crate) enum OptionalManaOutcome {
    Paid,
    Declined,
}

impl OptionalManaOutcome {
    /// Map the payment result onto the authored `InstructionBranch`.
    #[allow(dead_code)]
    pub(crate) const fn branch(self) -> InstructionBranch {
        match self {
            Self::Paid => InstructionBranch::Then,
            Self::Declined => InstructionBranch::Else,
        }
    }
}

fn is_nonzero_cost(price: &ManaCost) -> bool {
    price.generic != 0 || price.colored != [0; 6]
}

fn spent_covers_price(spent: &ManaPool, price: &ManaCost) -> bool {
    let mut remaining_total = 0u64;
    for index in 0..6 {
        let paid = u64::from(spent[index]);
        let required = u64::from(price.colored[index]);
        if paid < required {
            return false;
        }
        remaining_total = remaining_total.saturating_add(paid - required);
    }
    remaining_total >= u64::from(price.generic)
}

/// Publication seam for `OfferOptionalManaPayment`.
///
/// Authenticates non-controller `Operation::OfferOptionalManaPayment` payers
/// against the resolving stack entry's authored program via `catalog`.
fn publish_optional_mana_paid(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    payer: SeatId,
    payer_ref: &RecipientRef,
    spent: ManaPool,
) -> Result<(), Error> {
    let payers = bindings::bound_player_set(state, entry, payer_ref)?;
    if payers.as_slice() != [payer] {
        return Err(invalid_state(
            "optional mana payment publication lost its authenticated payer",
        ));
    }
    events::publish_resolution_mana_paid_with_catalog(
        state,
        catalog,
        entry.id,
        payer,
        spent,
        cause(entry),
        None,
    )
    .map_err(|error| effect_error(entry, error))?;
    Ok(())
}

/// Shared resolution anchor check for optional effect and optional mana prompts.
pub(crate) fn optional_choice_anchor(entry: &StackEntry) -> Result<(StackId, usize), Error> {
    if !entry.targets_checked {
        return Err(invalid_state(
            "optional instruction has not reached resolution preflight",
        ));
    }
    Ok((entry.id, entry.instruction))
}

/// Shared actor validation for `OptionalControlled` instructions.
pub(crate) fn validate_optional_actor(
    entry: &StackEntry,
    operation: &OptionalControlled,
    actor: SeatId,
) -> Result<(), Error> {
    if operation.actor == RecipientRef::Controller && actor != entry.object.controller {
        return Err(invalid_state(
            "optional offer no longer identifies this unresolved instruction",
        ));
    }
    Ok(())
}

/// Build an anchored resolution-time mana payment request (e.g. Echo,
/// CounterUnlessPaid, or optional fixed mana payment instructions).
#[allow(dead_code)]
pub(crate) fn prepare_optional_mana(
    entry: &StackEntry,
    payer: SeatId,
    price: &ManaCost,
    target_spell: Option<StackId>,
) -> Result<ResolutionManaRequest, Error> {
    let (resolving, _) = optional_choice_anchor(entry)?;
    if target_spell == Some(resolving) {
        return Err(invalid_state(
            "optional mana payment cannot target its own resolution",
        ));
    }
    Ok(ResolutionManaRequest {
        resolving,
        payer,
        price: price.clone(),
        target_spell,
    })
}

/// Validate that a held resolution mana request still anchors the exact active
/// instruction, payer, authored price, and optional target spell.
#[allow(dead_code)]
pub(crate) fn validate_optional_mana(
    entry: &StackEntry,
    request: &ResolutionManaRequest,
    expected_payer: SeatId,
    expected_price: &ManaCost,
    expected_target: Option<StackId>,
    error_detail: &'static str,
) -> Result<(), Error> {
    let (resolving, _) = optional_choice_anchor(entry)?;
    if request.resolving != resolving
        || request.payer != expected_payer
        || &request.price != expected_price
        || request.target_spell != expected_target
    {
        return Err(invalid_state(error_detail));
    }
    Ok(())
}

/// Map a committed resolution mana answer onto `OptionalAnswer`.
/// Callers with "unless paid" semantics invert the branch.
#[allow(dead_code)]
pub(crate) fn answer_from_mana(answer: &ResolutionPaymentAnswer) -> OptionalAnswer {
    match answer {
        ResolutionPaymentAnswer::Paid(_) => OptionalAnswer::Apply,
        ResolutionPaymentAnswer::Declined => OptionalAnswer::Decline,
    }
}

/// Held prompt state for `Operation::OfferOptionalManaPayment`.
/// Anchors the exact `InstructionPath` and resolution mana request across suspend/resume.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct OptionalManaRequest {
    request: ResolutionManaRequest,
    path: InstructionPath,
}

impl OptionalManaRequest {
    /// Prepare a suspendable prompt for `Operation::OfferOptionalManaPayment`.
    /// Returns `Ok(None)` if the bound payer is no longer in the game or its target departed.
    /// Fails closed on zero prices, empty `then_body`, invalid operands, or multi-payer sets.
    #[allow(dead_code)]
    pub(crate) fn prepare(
        state: &State,
        entry: &StackEntry,
        instruction_path: InstructionPath,
        payer_ref: &RecipientRef,
        price: &ManaCost,
        then_body: &[Operation],
        else_body: &[Operation],
    ) -> Result<Option<Self>, Error> {
        let (_, instruction_index) = optional_choice_anchor(entry)?;
        if instruction_path.root() != instruction_index {
            return Err(invalid_state(
                "optional mana payment path does not match the active stack cursor",
            ));
        }
        payer_ref.validate()?;
        if !is_nonzero_cost(price) {
            return Err(Error::new(
                ErrorCode::InvalidArtifact,
                "optional mana payment cost must be non-zero",
            ));
        }
        if then_body.is_empty() {
            return Err(Error::new(
                ErrorCode::InvalidArtifact,
                "optional mana payment requires a non-empty then body",
            ));
        }
        for op in then_body.iter().chain(else_body) {
            op.validate()?;
        }
        let payers = bindings::bound_player_set(state, entry, payer_ref)?;
        let payer = match payers.as_slice() {
            [] => return Ok(None),
            [seat] => *seat,
            _ => {
                return Err(Error::unsupported(
                    "resolution.optional_mana.multi_payer",
                    entry
                        .object
                        .program
                        .ability
                        .as_deref()
                        .unwrap_or(&entry.object.program.card),
                    "optional mana payment requires exactly one live payer",
                ));
            }
        };
        let request = prepare_optional_mana(entry, payer, price, None)?;
        Ok(Some(Self {
            request,
            path: instruction_path,
        }))
    }

    #[allow(dead_code)]
    pub(crate) fn actor(&self) -> SeatId {
        self.request.payer
    }

    #[allow(dead_code)]
    pub(crate) fn path(&self) -> &InstructionPath {
        &self.path
    }

    #[allow(dead_code)]
    pub(crate) fn mana_request(&self) -> &ResolutionManaRequest {
        &self.request
    }

    #[allow(dead_code)]
    pub(crate) fn price(&self) -> &ManaCost {
        &self.request.price
    }

    /// Re-verify anchor, live payer identity, and authored non-zero price.
    #[allow(dead_code)]
    pub(crate) fn validate(
        &self,
        state: &State,
        entry: &StackEntry,
        payer_ref: &RecipientRef,
        price: &ManaCost,
    ) -> Result<(), Error> {
        let (_, instruction_index) = optional_choice_anchor(entry)?;
        if self.path.root() != instruction_index || !is_nonzero_cost(price) {
            return Err(invalid_state(
                "optional mana payment lost its exact anchor, payer, or authored price",
            ));
        }
        let payers = bindings::bound_player_set(state, entry, payer_ref)?;
        if payers.as_slice() != [self.request.payer] {
            return Err(invalid_state(
                "optional mana payment reply belongs to a different or departed payer",
            ));
        }
        validate_optional_mana(
            entry,
            &self.request,
            self.request.payer,
            price,
            None,
            "optional mana payment lost its exact anchor, payer, or authored price",
        )
    }

    /// Validate this held request against the compiled `Operation::OfferOptionalManaPayment`.
    #[allow(dead_code)]
    pub(crate) fn validate_operation(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<(), Error> {
        let Operation::OfferOptionalManaPayment {
            payer,
            price,
            then_body,
            ..
        } = path::operation_at(catalog, entry, &self.path)?
        else {
            return Err(invalid_state(
                "optional mana payment continuation lost its authored parent",
            ));
        };
        if then_body.is_empty() {
            return Err(Error::new(
                ErrorCode::InvalidArtifact,
                "optional mana payment requires a non-empty then body",
            ));
        }
        self.validate(state, entry, payer, price)
    }

    /// Build the interactive decision choice slots for the held mana payment offer.
    #[allow(dead_code)]
    pub(crate) fn slots(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        payer_ref: &RecipientRef,
        price: &ManaCost,
    ) -> Result<Vec<ChoiceSlot>, Error> {
        self.validate(state, entry, payer_ref, price)?;
        actions::resolution_mana_slots(state, catalog, &self.request)
    }

    /// Quote a partial selection for the held optional mana payment offer.
    #[allow(dead_code)]
    pub(crate) fn quote(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        payer_ref: &RecipientRef,
        price: &ManaCost,
        prefix: &Selection,
    ) -> Result<PaymentQuote, Error> {
        self.validate(state, entry, payer_ref, price)?;
        actions::resolution_mana_quote(state, catalog, &self.request, prefix)
    }

    /// Fail-closed verification and commitment of the player's pay/decline selection.
    /// Publishes `ResolutionManaPaid` on paid answers after verifying spent mana covers `price`.
    #[allow(dead_code)]
    pub(crate) fn commit_payment(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        payer_ref: &RecipientRef,
        price: &ManaCost,
        selection: &Selection,
    ) -> Result<OptionalManaOutcome, Error> {
        self.validate(state, entry, payer_ref, price)?;
        match actions::commit_resolution_mana(state, catalog, &self.request, selection)? {
            ResolutionPaymentAnswer::Paid(spent) => {
                if !spent_covers_price(&spent, price) {
                    return Err(invalid_state(
                        "committed optional mana payment does not cover the authored cost",
                    ));
                }
                publish_optional_mana_paid(
                    state,
                    catalog,
                    entry,
                    self.request.payer,
                    payer_ref,
                    spent,
                )?;
                Ok(OptionalManaOutcome::Paid)
            }
            ResolutionPaymentAnswer::Declined => Ok(OptionalManaOutcome::Declined),
        }
    }

    /// Resume `Operation::OfferOptionalManaPayment` after the player replies.
    /// Executes `then_body` (`InstructionBranch::Then`) on payment, `else_body`
    /// (`InstructionBranch::Else`) on decline, or advances past the parent when
    /// declined with an empty `else_body`.
    #[allow(dead_code)]
    pub(crate) fn resume(
        self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        selection: &Selection,
    ) -> Result<EffectProgress, Error> {
        let actual = path::operation_at(catalog, entry, &self.path)?;
        let Operation::OfferOptionalManaPayment {
            payer,
            price,
            then_body,
            else_body,
        } = actual
        else {
            return Err(invalid_state(
                "optional mana payment reply lost its authored parent",
            ));
        };
        let outcome = self.commit_payment(state, catalog, entry, payer, price, selection)?;
        let selected_body = match outcome {
            OptionalManaOutcome::Paid => then_body.as_slice(),
            OptionalManaOutcome::Declined => else_body.as_slice(),
        };
        if !selected_body.is_empty() {
            let child = path::enter_branch(actual, &self.path, outcome.branch())?
                .ok_or_else(|| invalid_state("optional mana branch has no executable child"))?;
            return execute_v4_path(state, catalog, entry, child);
        }
        if let Some(next) = path::after_child_commit(catalog, entry, &self.path)? {
            return execute_v4_path(state, catalog, entry, next);
        }
        Ok(completed(false))
    }
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct OptionalRequest {
    stack: StackId,
    parent: usize,
    actor: SeatId,
}

impl OptionalRequest {
    pub(crate) fn prepare(
        entry: &StackEntry,
        operation: &OptionalControlled,
        actor: SeatId,
    ) -> Result<Self, Error> {
        let (stack, parent) = optional_choice_anchor(entry)?;
        if !operation.has_closed_body() {
            return Err(Error::new(
                ErrorCode::InvalidArtifact,
                "optional instruction requires the closed controller choice and one supported free child",
            ));
        }
        validate_optional_actor(entry, operation, actor)?;
        Ok(Self {
            stack,
            parent,
            actor,
        })
    }

    pub(crate) fn actor(self) -> SeatId {
        self.actor
    }

    pub(crate) fn validate(
        self,
        entry: &StackEntry,
        operation: &OptionalControlled,
    ) -> Result<(), Error> {
        if self != Self::prepare(entry, operation, self.actor)? {
            return Err(invalid_state(
                "optional offer no longer identifies this unresolved instruction",
            ));
        }
        Ok(())
    }

    /// Decline completes the parent. Apply starts its only child at cursor zero.
    /// External pilot/decision/offer/revision checks remain in scheduler.
    pub(crate) fn choose(
        self,
        entry: &StackEntry,
        operation: &OptionalControlled,
        answer: OptionalAnswer,
    ) -> Result<Option<OptionalBranch>, Error> {
        self.validate(entry, operation)?;
        Ok(match answer {
            OptionalAnswer::Apply => Some(OptionalBranch {
                request: self,
                next_child: 0,
            }),
            OptionalAnswer::Decline => None,
        })
    }
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct OptionalBranch {
    request: OptionalRequest,
    next_child: usize,
}

impl OptionalBranch {
    /// The parent remains on the same stack cursor while its child is running.
    /// Resolve the borrowed child through the existing instruction executor.
    pub(crate) fn instruction<'a>(
        self,
        entry: &StackEntry,
        operation: &'a OptionalControlled,
    ) -> Result<&'a Operation, Error> {
        self.request.validate(entry, operation)?;
        operation
            .body
            .get(self.next_child)
            .ok_or_else(|| invalid_state("optional continuation has no current child"))
    }

    /// Consume this cursor after the ordinary executor reports a committed step.
    /// A pending nested choice keeps this cursor unchanged in its continuation.
    /// The return of None lets scheduler advance the parent exactly once.
    pub(crate) fn committed_child(
        mut self,
        entry: &StackEntry,
        operation: &OptionalControlled,
        result: InstructionOutcome,
    ) -> Result<Option<Self>, Error> {
        self.instruction(entry, operation)?;
        if !matches!(
            result,
            InstructionOutcome::Applied | InstructionOutcome::Skipped
        ) {
            return Err(invalid_state(
                "optional child did not complete its instruction",
            ));
        }
        self.next_child += 1;
        Ok((self.next_child < operation.body.len()).then_some(self))
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::game::scheduler::{ProgramRef, StackKind, StackObject};

    fn sample_entry(targets_checked: bool) -> StackEntry {
        StackEntry {
            id: StackId(7),
            note: None,
            public_announcement: None,
            paid_cost: None,
            previous_effect_result: None,
            action_announcement: None,
            trigger_context: Default::default(),
            trigger_source_damage: None,
            triggered_modes: Vec::new(),
            triggered_target_groups: Vec::new(),
            trigger_declaration: None,
            trigger_occurrence: None,
            counter_target_snapshot: None,
            ward_payment: None,
            object: StackObject {
                controller: SeatId(0),
                kind: StackKind::TriggeredAbility,
                source: None,
                program: ProgramRef {
                    card: "card-opt".into(),
                    ability: Some("card-opt:trigger".into()),
                },
                targets: vec![],
            },
            instruction: 2,
            targets_checked,
        }
    }

    #[test]
    fn optional_mana_anchors_reject_unchecked_self_target_and_mismatches() {
        let unchecked = sample_entry(false);
        assert!(optional_choice_anchor(&unchecked).is_err());

        let entry = sample_entry(true);
        let price = ManaCost {
            generic: 2,
            colored: [0; 6],
        };
        assert!(prepare_optional_mana(&entry, SeatId(1), &price, Some(entry.id)).is_err());

        let target_spell = Some(StackId(9));
        let request = prepare_optional_mana(&entry, SeatId(1), &price, target_spell).unwrap();
        assert!(
            validate_optional_mana(&entry, &request, SeatId(1), &price, target_spell, "bad")
                .is_ok()
        );
        assert!(
            validate_optional_mana(&entry, &request, SeatId(0), &price, target_spell, "bad")
                .is_err()
        );
        let other_price = ManaCost {
            generic: 3,
            colored: [0; 6],
        };
        assert!(
            validate_optional_mana(&entry, &request, SeatId(1), &other_price, target_spell, "bad")
                .is_err()
        );
        assert!(validate_optional_mana(&entry, &request, SeatId(1), &price, None, "bad").is_err());
        assert_eq!(answer_from_mana(&ResolutionPaymentAnswer::Declined), OptionalAnswer::Decline);
        assert_eq!(answer_from_mana(&ResolutionPaymentAnswer::Paid([0; 6])), OptionalAnswer::Apply);
    }

    #[test]
    fn optional_mana_payment_verification_and_branch_mapping() {
        let price = ManaCost {
            generic: 1,
            colored: [0, 1, 0, 0, 0, 0],
        };
        assert!(is_nonzero_cost(&price));
        assert!(spent_covers_price(&[0, 2, 0, 0, 0, 0], &price));
        assert!(spent_covers_price(&[1, 1, 0, 0, 0, 0], &price));
        assert!(!spent_covers_price(&[0, 1, 0, 0, 0, 0], &price));
        assert!(!spent_covers_price(&[2, 0, 0, 0, 0, 0], &price));
        assert_eq!(OptionalManaOutcome::Paid.branch(), InstructionBranch::Then);
        assert_eq!(
            OptionalManaOutcome::Declined.branch(),
            InstructionBranch::Else
        );
    }

    #[test]
    fn optional_request_and_branch_advance_offer_draw_once() {
        let entry = sample_entry(true);
        let offer_draw = OptionalControlled {
            actor: RecipientRef::Controller,
            body: vec![Operation::Draw { amount: 1 }],
        };
        assert!(OptionalRequest::prepare(&entry, &offer_draw, SeatId(1)).is_err());
        let request = OptionalRequest::prepare(&entry, &offer_draw, SeatId(0)).unwrap();
        assert_eq!(request.actor(), SeatId(0));
        assert!(
            request
                .choose(&entry, &offer_draw, OptionalAnswer::Decline)
                .unwrap()
                .is_none()
        );
        let branch = request
            .choose(&entry, &offer_draw, OptionalAnswer::Apply)
            .unwrap()
            .unwrap();
        assert_eq!(
            branch.instruction(&entry, &offer_draw).unwrap(),
            &Operation::Draw { amount: 1 }
        );
        assert!(
            branch
                .committed_child(&entry, &offer_draw, InstructionOutcome::Applied)
                .unwrap()
                .is_none()
        );
    }
}
