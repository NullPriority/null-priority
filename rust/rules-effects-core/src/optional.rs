//! Resume a closed yes/no instruction or optional resolution mana payment
//! using the ordinary effect cursor and shared anchor validation.

#[allow(unused_imports)]
use crate::ext_prelude::*;

pub use np_rules_state_data::effects::optional::{OptionalManaRequest, OptionalRequest, OptionalBranch};

use super::{
    EffectProgress, InstructionOutcome, bindings, cause, completed, effect_error, execute_v4_path,
    invalid_state, path,
};
use crate::compat::{event_journal, stack_entries};
use crate::host::{EffectsCoreHost, PaymentQuote, ResolutionPaymentAnswer};
use np_rules_state_data::actions::ResolutionManaRequest;
use np_rules_state_data::artifacts::instruction::Operation;
use np_rules_state_data::artifacts::instruction_path::{InstructionBranch, InstructionPath};
use np_rules_state_data::artifacts::recipient::OptionalControlled;
use np_rules_state_data::artifacts::{Catalog, ManaCost, RecipientRef};
use np_rules_state_data::events;
use np_rules_state_data::scheduler::StackEntry;
use np_rules_state_data::state::{ManaPool, SeatId, StackId, State};
use np_rules_state_data::wire::{ChoiceSlot, Error, ErrorCode, Selection};
use serde::{Deserialize, Serialize};

/// The scheduler's existing scoped choice decoder supplies this closed reply.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum OptionalAnswer {
    Apply,
    Decline,
}

/// Outcome of committing an `OfferOptionalManaPayment` decision.
#[allow(dead_code)]
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum OptionalManaOutcome {
    Paid,
    Declined,
}

impl OptionalManaOutcome {
    /// Map the payment result onto the authored `InstructionBranch`.
    #[allow(dead_code)]
    pub const fn branch(self) -> InstructionBranch {
        match self {
            Self::Paid => InstructionBranch::Then,
            Self::Declined => InstructionBranch::Else,
        }
    }
}

pub use np_card_program::vocabulary::optional_result::result_limit;

pub use np_card_program::vocabulary::optional_result::valid_event_result;

fn active_result_limit<'a>(
    catalog: &'a Catalog,
    entry: &StackEntry,
) -> Result<Option<(np_rules_state_data::state::ObjectRef, &'a str)>, Error> {
    let ability = entry.object.program.ability.as_deref().and_then(|id| catalog.ability(id));
    let Some(ability) = ability.filter(|ability| result_limit(ability).is_some()) else {
        return Ok(None);
    };
    let source = entry.object.source.ok_or_else(|| invalid_state("limited optional result has no source"))?;
    if entry.trigger_occurrence.is_none() || entry.object.kind != np_rules_state_data::scheduler::StackKind::TriggeredAbility {
        return Err(invalid_state("limited optional result lacks a trigger receipt"));
    }
    Ok(Some((source, &ability.id)))
}

pub fn result_available(host: &dyn EffectsCoreHost, state: &State, catalog: &Catalog, entry: &StackEntry) -> Result<bool, Error> {
    let Some((source, ability)) = active_result_limit(catalog, entry)? else { return Ok(true) };
    Ok(host.optional_trigger_result_available(state, source, ability))
}

pub fn commit_result(host: &dyn EffectsCoreHost, state: &mut State, catalog: &Catalog, entry: &StackEntry) -> Result<(), Error> {
    let Some((source, ability)) = active_result_limit(catalog, entry)? else { return Ok(()) };
    if stack_entries(state).last() != Some(entry) {
        return Err(invalid_state("limited optional result lost its resolving stack entry"));
    }
    if !host.claim_optional_trigger_result(state, source, ability)
        .map_err(|error| effect_error(entry, error))? {
        return Err(invalid_state("limited optional result was already chosen"));
    }
    Ok(())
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
    host: &dyn EffectsCoreHost,
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    payer: SeatId,
    payer_ref: &RecipientRef,
    spent: ManaPool,
) -> Result<(), Error> {
    let payers = bindings::bound_player_set(host, state, entry, payer_ref)?;
    if payers.as_slice() != [payer] {
        return Err(invalid_state(
            "optional mana payment publication lost its authenticated payer",
        ));
    }
    host.publish_resolution_mana_paid_with_catalog(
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
pub fn optional_choice_anchor(entry: &StackEntry) -> Result<(StackId, usize), Error> {
    if !entry.targets_checked {
        return Err(invalid_state(
            "optional instruction has not reached resolution preflight",
        ));
    }
    Ok((entry.id, entry.instruction))
}

/// Shared actor validation for `OptionalControlled` instructions.
pub fn validate_optional_actor(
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
pub fn prepare_optional_mana(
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
        hybrid_wb: false,
        hybrid_colors: None,
        life_cost: 0,
        target_spell,
    })
}

/// Validate that a held resolution mana request still anchors the exact active
/// instruction, payer, authored price, optional target spell, and non-hybrid
/// mode.
#[allow(dead_code)]
pub fn validate_optional_mana(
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
        || request.hybrid_wb
        || request.hybrid_colors.is_some()
        || request.life_cost != 0
    {
        return Err(invalid_state(error_detail));
    }
    Ok(())
}

/// Build an anchored resolution-time hybrid `{W/B}` mana payment request
/// (CR 702.101 Extort).
#[allow(dead_code)]
pub fn prepare_optional_hybrid_wb_mana(
    entry: &StackEntry,
    payer: SeatId,
    price: &ManaCost,
) -> Result<ResolutionManaRequest, Error> {
    let (resolving, _) = optional_choice_anchor(entry)?;
    Ok(ResolutionManaRequest {
        resolving,
        payer,
        price: price.clone(),
        hybrid_wb: true,
        hybrid_colors: None,
        life_cost: 0,
        target_spell: None,
    })
}

/// Validate that a held hybrid `{W/B}` resolution mana request still anchors
/// the exact active instruction, payer, authored price, no target spell, and
/// `hybrid_wb: true`.
#[allow(dead_code)]
pub fn validate_optional_hybrid_wb_mana(
    entry: &StackEntry,
    request: &ResolutionManaRequest,
    expected_payer: SeatId,
    expected_price: &ManaCost,
    error_detail: &'static str,
) -> Result<(), Error> {
    let (resolving, _) = optional_choice_anchor(entry)?;
    if request.resolving != resolving
        || request.payer != expected_payer
        || &request.price != expected_price
        || request.target_spell.is_some()
        || !request.hybrid_wb
        || request.hybrid_colors.is_some()
        || request.life_cost != 0
    {
        return Err(invalid_state(error_detail));
    }
    Ok(())
}

/// Map a committed resolution mana answer onto `OptionalAnswer`.
/// Callers with "unless paid" semantics invert the branch.
#[allow(dead_code)]
pub fn answer_from_mana(answer: &ResolutionPaymentAnswer) -> OptionalAnswer {
    match answer {
        ResolutionPaymentAnswer::Paid(_) => OptionalAnswer::Apply,
        ResolutionPaymentAnswer::Declined => OptionalAnswer::Decline,
    }
}

pub fn retarget_declined(state: &State, entry: &StackEntry) -> Result<bool, Error> {
    use np_rules_state_data::scheduler;
    let mut declined = false;
    for row in event_journal(state) {
        let events::EventKind::Scheduler(scheduler::SchedulerEvent::RetargetPaymentDeclined {
            payer, resolver, stack,
        }) = &row.kind else { continue };
        if *resolver != entry.id { continue; }
        if declined || row.cause.is_none() || row.cause != entry.public_announcement
            || entry.object.targets != [np_rules_state_data::wire::Target::Stack { stack: *stack }]
            || !stack_entries(state).iter().any(|spell| spell.id == *stack
                && spell.object.kind == scheduler::StackKind::Spell && spell.object.controller == *payer)
        {
            return Err(invalid_state("Invalid retarget payment decline receipt"));
        }
        declined = true;
    }
    Ok(declined)
}


pub trait OptionalManaRequestExt: Sized {
    fn prepare_flexible(
        entry: &StackEntry, path: InstructionPath, cost: np_rules_state_data::artifacts::instruction::FlexibleManaPrice,
    ) -> Result<Self, Error>;
    fn prepare(
        host: &dyn EffectsCoreHost,
        state: &State,
        entry: &StackEntry,
        instruction_path: InstructionPath,
        payer_ref: &RecipientRef,
        price: &ManaCost,
        then_body: &[Operation],
        else_body: &[Operation],
    ) -> Result<Option<Self>, Error>;
    fn actor(&self) -> SeatId;
    fn path(&self) -> &InstructionPath;
    fn mana_request(&self) -> &ResolutionManaRequest;
    fn price(&self) -> &ManaCost;
    fn validate(
        &self,
        host: &dyn EffectsCoreHost,
        state: &State,
        entry: &StackEntry,
        payer_ref: &RecipientRef,
        price: &ManaCost,
    ) -> Result<(), Error>;
    fn validate_operation(
        &self,
        host: &dyn EffectsCoreHost,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<(), Error>;
    fn slots(
        &self,
        host: &dyn EffectsCoreHost,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        payer_ref: &RecipientRef,
        price: &ManaCost,
    ) -> Result<Vec<ChoiceSlot>, Error>;
    fn quote(
        &self,
        host: &dyn EffectsCoreHost,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        payer_ref: &RecipientRef,
        price: &ManaCost,
        prefix: &Selection,
    ) -> Result<PaymentQuote, Error>;
    fn commit_payment(
        &self,
        host: &dyn EffectsCoreHost,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        payer_ref: &RecipientRef,
        price: &ManaCost,
        selection: &Selection,
    ) -> Result<OptionalManaOutcome, Error>;
    fn resume(
        self,
        host: &dyn EffectsCoreHost,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        selection: &Selection,
    ) -> Result<EffectProgress, Error>;
}

impl OptionalManaRequestExt for OptionalManaRequest {
    fn prepare_flexible(
        entry: &StackEntry, path: InstructionPath, cost: np_rules_state_data::artifacts::instruction::FlexibleManaPrice,
    ) -> Result<Self, Error> {
        use np_rules_state_data::artifacts::instruction::FlexibleManaPrice;
        cost.validate()?;
        if path.root() != optional_choice_anchor(entry)?.1 || !path.children().is_empty() {
            return Err(invalid_state("Flexible mana payment lost its exact root instruction"));
        }
        let (price, colors, life) = match cost {
            FlexibleManaPrice::Hybrid { colors, count } =>
                (ManaCost { generic: count, colored: [0; 6] }, Some(colors), 0),
            FlexibleManaPrice::ManaAndLife { mana, life } => (mana, None, life),
        };
        let mut request = prepare_optional_mana(entry, entry.object.controller, &price, None)?;
        request.hybrid_colors = colors;
        request.life_cost = life;
        Ok(Self { request, path })
    }
    fn prepare(
        host: &dyn EffectsCoreHost,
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
        if then_body.is_empty() && else_body.is_empty() {
            return Err(Error::new(
                ErrorCode::InvalidArtifact,
                "optional mana payment requires a non-empty then or else body",
            ));
        }
        for op in then_body.iter().chain(else_body) {
            op.validate()?;
        }
        let payers = bindings::bound_player_set(host, state, entry, payer_ref)?;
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
    fn actor(&self) -> SeatId {
        self.request.payer
    }
    fn path(&self) -> &InstructionPath {
        &self.path
    }
    fn mana_request(&self) -> &ResolutionManaRequest {
        &self.request
    }
    fn price(&self) -> &ManaCost {
        &self.request.price
    }
    fn validate(
        &self,
        host: &dyn EffectsCoreHost,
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
        let payers = bindings::bound_player_set(host, state, entry, payer_ref)?;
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
    fn validate_operation(
        &self,
        host: &dyn EffectsCoreHost,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<(), Error> {
        if let Operation::OfferFlexibleManaPayment { cost, .. } = path::operation_at(host, catalog, entry, &self.path)? {
            if *self != Self::prepare_flexible(entry, self.path.clone(), *cost)? {
                return Err(invalid_state("Flexible mana payment changed its authored cost or payer"));
            }
            return Ok(());
        }
        if path::operation_at(host, catalog, entry, &self.path)?.is_retarget_payment()
            && retarget_declined(state, entry)?
        {
            return Err(invalid_state("Already declined retarget payment cannot be restored"));
        }
        let Operation::OfferOptionalManaPayment {
            payer,
            price,
            then_body,
            else_body,
        } = path::operation_at(host, catalog, entry, &self.path)?
        else {
            return Err(invalid_state(
                "optional mana payment continuation lost its authored parent",
            ));
        };
        if then_body.is_empty() && else_body.is_empty() {
            return Err(Error::new(
                ErrorCode::InvalidArtifact,
                "optional mana payment requires a non-empty then or else body",
            ));
        }
        self.validate(host, state, entry, payer, price)
    }
    fn slots(
        &self,
        host: &dyn EffectsCoreHost,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        payer_ref: &RecipientRef,
        price: &ManaCost,
    ) -> Result<Vec<ChoiceSlot>, Error> {
        self.validate(host, state, entry, payer_ref, price)?;
        host.resolution_mana_slots(state, catalog, &self.request)
    }
    fn quote(
        &self,
        host: &dyn EffectsCoreHost,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        payer_ref: &RecipientRef,
        price: &ManaCost,
        prefix: &Selection,
    ) -> Result<PaymentQuote, Error> {
        self.validate(host, state, entry, payer_ref, price)?;
        host.resolution_mana_quote(state, catalog, &self.request, prefix)
    }
    fn commit_payment(
        &self,
        host: &dyn EffectsCoreHost,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        payer_ref: &RecipientRef,
        price: &ManaCost,
        selection: &Selection,
    ) -> Result<OptionalManaOutcome, Error> {
        self.validate(host, state, entry, payer_ref, price)?;
        match host.commit_resolution_mana(state, catalog, &self.request, selection)? {
            ResolutionPaymentAnswer::Paid(spent) => {
                if !spent_covers_price(&spent, price) {
                    return Err(invalid_state(
                        "committed optional mana payment does not cover the authored cost",
                    ));
                }
                publish_optional_mana_paid(
                    host,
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
    fn resume(
        self,
        host: &dyn EffectsCoreHost,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        selection: &Selection,
    ) -> Result<EffectProgress, Error> {
        let actual = path::operation_at(host, catalog, entry, &self.path)?;
        if let Operation::OfferFlexibleManaPayment { .. } = actual {
            self.validate_operation(host, state, catalog, entry)?;
            if let ResolutionPaymentAnswer::Paid(spent) =
                host.commit_resolution_mana(state, catalog, &self.request, selection)?
            {
                if self.request.life_cost != 0 {
                    host.pay_life_with_event(state, catalog, self.request.payer, self.request.life_cost, None, cause(entry))?
                        .ok_or_else(|| invalid_state("Flexible mana payment lacks its actual life debit"))?;
                }
                publish_optional_mana_paid(host, state, catalog, entry, self.request.payer, &RecipientRef::Controller, spent)?;
                let child = path::enter_branch(actual, &self.path, InstructionBranch::Then)?
                    .ok_or_else(|| invalid_state("Flexible mana payment lost its paid result"))?;
                return execute_v4_path(host, state, catalog, entry, child);
            }
            return Ok(completed(false));
        }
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
        if then_body.is_empty() && else_body.is_empty() {
            return Err(Error::new(
                ErrorCode::InvalidArtifact,
                "optional mana payment requires a non-empty then or else body",
            ));
        }
        if actual.is_retarget_payment() && retarget_declined(state, entry)? {
            return Err(invalid_state("Retarget payment has already been declined"));
        }
        let outcome = self.commit_payment(host, state, catalog, entry, payer, price, selection)?;
        if actual.is_upkeep_loss_payment() && outcome == OptionalManaOutcome::Declined {
            if self.request.payer != entry.object.controller || !self.path.children().is_empty() {
                return Err(invalid_state("upkeep payment lost its original controller or instruction"));
            }
            return Ok(EffectProgress::Complete(InstructionOutcome::ControllerLoses));
        }
        if actual.is_retarget_payment() && outcome == OptionalManaOutcome::Declined {
            let [np_rules_state_data::wire::Target::Stack { stack }] = entry.object.targets.as_slice()
                else { return Err(invalid_state("Retarget payment lost its stack target")); };
            let announcement = entry.public_announcement
                .ok_or_else(|| invalid_state("Retarget payment lost its announcement"))?;
            host.emit_caused(state, announcement, events::EventKind::Scheduler(
                np_rules_state_data::scheduler::SchedulerEvent::RetargetPaymentDeclined {
                    payer: self.request.payer, resolver: entry.id, stack: *stack,
                },
            ))?;
        }
        let selected_body = match outcome {
            OptionalManaOutcome::Paid => then_body.as_slice(),
            OptionalManaOutcome::Declined => else_body.as_slice(),
        };
        if !selected_body.is_empty() {
            let child = path::enter_branch(actual, &self.path, outcome.branch())?
                .ok_or_else(|| invalid_state("optional mana branch has no executable child"))?;
            return execute_v4_path(host, state, catalog, entry, child);
        }
        if let Some(next) = path::after_child_commit(host, catalog, entry, &self.path)? {
            return execute_v4_path(host, state, catalog, entry, next);
        }
        Ok(completed(matches!(outcome, OptionalManaOutcome::Paid)))
    }
}


pub trait OptionalRequestExt: Sized {
    fn prepare(
        entry: &StackEntry,
        operation: &OptionalControlled,
        actor: SeatId,
    ) -> Result<Self, Error>;
    fn actor(self) -> SeatId;
    fn validate(
        self,
        entry: &StackEntry,
        operation: &OptionalControlled,
    ) -> Result<(), Error>;
    fn choose(
        self,
        entry: &StackEntry,
        operation: &OptionalControlled,
        answer: OptionalAnswer,
    ) -> Result<Option<OptionalBranch>, Error>;
}

impl OptionalRequestExt for OptionalRequest {
    fn prepare(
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
    fn actor(self) -> SeatId {
        self.actor
    }
    fn validate(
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
    fn choose(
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


pub trait OptionalBranchExt: Sized {
    fn instruction<'a>(
        self,
        entry: &StackEntry,
        operation: &'a OptionalControlled,
    ) -> Result<&'a Operation, Error>;
    fn committed_child(
        self,
        entry: &StackEntry,
        operation: &OptionalControlled,
        result: InstructionOutcome,
    ) -> Result<Option<Self>, Error>;
}

impl OptionalBranchExt for OptionalBranch {
    fn instruction<'a>(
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
    fn committed_child(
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
    #[allow(unused_imports)] use crate::ext_prelude::*;
    use super::*;
    use np_rules_state_data::scheduler::{ProgramRef, StackKind, StackObject};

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
            triggered_damage_shares: Vec::new(),
            trigger_declaration: None,
            trigger_occurrence: None,
            counter_target_snapshot: None,
            is_copy: false,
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
            reflexive_body: Vec::new(),
            reflexive_paid_x: None,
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

        let extort_price = ManaCost {
            generic: 1,
            colored: [0; 6],
        };
        assert!(prepare_optional_hybrid_wb_mana(&unchecked, SeatId(0), &extort_price).is_err());
        let hybrid = prepare_optional_hybrid_wb_mana(&entry, SeatId(0), &extort_price).unwrap();
        assert!(hybrid.hybrid_wb);
        assert_eq!(hybrid.target_spell, None);
        assert!(
            validate_optional_hybrid_wb_mana(&entry, &hybrid, SeatId(0), &extort_price, "bad")
                .is_ok()
        );
        assert!(
            validate_optional_hybrid_wb_mana(&entry, &hybrid, SeatId(1), &extort_price, "bad")
                .is_err()
        );
        assert!(
            validate_optional_hybrid_wb_mana(&entry, &hybrid, SeatId(0), &other_price, "bad")
                .is_err()
        );
        assert!(
            validate_optional_hybrid_wb_mana(&entry, &request, SeatId(1), &price, "bad").is_err()
        );
        assert!(
            validate_optional_mana(&entry, &hybrid, SeatId(0), &extort_price, None, "bad").is_err()
        );
        let mut targeted_hybrid = hybrid;
        targeted_hybrid.target_spell = Some(StackId(9));
        assert!(
            validate_optional_hybrid_wb_mana(
                &entry,
                &targeted_hybrid,
                SeatId(0),
                &extort_price,
                "bad"
            )
            .is_err()
        );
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

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn optional_mana_empty_then_pays_declines_and_rejects_both_empty() {}
}
