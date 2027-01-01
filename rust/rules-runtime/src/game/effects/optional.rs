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

pub(super) fn result_limit(ability: &crate::game::artifacts::AbilityDefinition) -> Option<&events::Subscription> {
    use crate::game::artifacts::AbilityKind;
    let AbilityKind::Triggered { event } = &ability.kind else { return None };
    event.subscriptions().iter().find(|sub| sub.limit == Some(events::UsageLimit::OncePerTurnOptionalResult))
}

pub(super) fn valid_event_result(
    ability: &crate::game::artifacts::AbilityDefinition,
    subscription: &events::Subscription,
) -> bool {
    use crate::game::artifacts::{AbilityKind, CardType, ControllerRelation, CounterKind, ObjectPredicate, TriggerEvent};
    use crate::game::artifacts::quantity::{AmountExpr, BoundAmountRef};
    use crate::game::artifacts::trigger::{LifeDirection, PlayerRelation};
    use crate::game::events::{Cardinality, SourceRoster, SubjectRelation, Timing};
    use crate::game::state::Zone;

    if !matches!(&ability.kind, AbilityKind::Triggered { event: TriggerEvent::Subscription(one) }
        if one == subscription)
        || ability.has_mode_shape() || ability.costs.is_some() || !ability.targets.is_empty()
        || !ability.target_groups.is_empty() || subscription.source != SourceRoster::Battlefield
        || subscription.cardinality != Cardinality::EachMember || subscription.intervening.is_some()
    {
        return false;
    }
    let [Operation::OptionalControlled { optional }] = ability.instructions.as_slice() else { return false };
    if optional.actor != RecipientRef::Controller {
        return false;
    }
    let amount = AmountExpr::Captured(BoundAmountRef::CommittedEventAmount);
    let any = ObjectPredicate { zones: vec![Zone::Battlefield], ..Default::default() };
    let creature = ObjectPredicate { types_any: vec![CardType::Creature], ..any.clone() };
    let controlled_creature = ObjectPredicate {
        controller: ControllerRelation::ContextController, ..creature.clone()
    };
    match (&subscription.timing, optional.body.as_slice()) {
        (Timing::CounterPlaced { subject, predicate, counter, per_counter: false, threshold: None,
            actor_controller: true }, [Operation::DrawAmount { amount: count }]) =>
            counter.as_deref() == Some("+1/+1") && *count == amount
                && ((*subject == SubjectRelation::Source && *predicate == any)
                    || (*subject == SubjectRelation::Any && *predicate == controlled_creature)),
        (Timing::CounterPlaced { subject: SubjectRelation::Any, predicate, counter, per_counter: false,
            threshold: None, actor_controller: true },
            [Operation::GainLifeAmount { amount: count, recipient: RecipientRef::Controller }]) =>
            counter.as_deref() == Some("+1/+1") && *count == amount && *predicate == creature,
        (Timing::Life { recipient: PlayerRelation::Controller, direction: LifeDirection::Gain },
            [Operation::PlaceCountersOnSetAmount { predicate, kind: CounterKind::PlusOnePlusOne,
                amount: count }]) => *count == amount && *predicate == (ObjectPredicate {
                    controller: ControllerRelation::ContextController,
                    types_all: vec![CardType::Creature], ..any
                }),
        _ => false,
    }
}

fn active_result_limit<'a>(
    catalog: &'a Catalog,
    entry: &StackEntry,
) -> Result<Option<(crate::game::state::ObjectRef, &'a str)>, Error> {
    let ability = entry.object.program.ability.as_deref().and_then(|id| catalog.ability(id));
    let Some(ability) = ability.filter(|ability| result_limit(ability).is_some()) else {
        return Ok(None);
    };
    let source = entry.object.source.ok_or_else(|| invalid_state("limited optional result has no source"))?;
    if entry.trigger_occurrence.is_none() || entry.object.kind != crate::game::scheduler::StackKind::TriggeredAbility {
        return Err(invalid_state("limited optional result lacks a trigger receipt"));
    }
    Ok(Some((source, &ability.id)))
}

pub(super) fn result_available(state: &State, catalog: &Catalog, entry: &StackEntry) -> Result<bool, Error> {
    let Some((source, ability)) = active_result_limit(catalog, entry)? else { return Ok(true) };
    Ok(events::optional_trigger_result_available(state, source, ability))
}

pub(super) fn commit_result(state: &mut State, catalog: &Catalog, entry: &StackEntry) -> Result<(), Error> {
    let Some((source, ability)) = active_result_limit(catalog, entry)? else { return Ok(()) };
    if crate::game::scheduler::stack(state).last() != Some(entry) {
        return Err(invalid_state("limited optional result lost its resolving stack entry"));
    }
    if !events::claim_optional_trigger_result(state, source, ability)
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
pub(crate) fn prepare_optional_hybrid_wb_mana(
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
pub(crate) fn validate_optional_hybrid_wb_mana(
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
pub(crate) fn answer_from_mana(answer: &ResolutionPaymentAnswer) -> OptionalAnswer {
    match answer {
        ResolutionPaymentAnswer::Paid(_) => OptionalAnswer::Apply,
        ResolutionPaymentAnswer::Declined => OptionalAnswer::Decline,
    }
}

pub(super) fn retarget_declined(state: &State, entry: &StackEntry) -> Result<bool, Error> {
    use crate::game::scheduler;
    let mut declined = false;
    for row in events::journal(state) {
        let events::EventKind::Scheduler(scheduler::SchedulerEvent::RetargetPaymentDeclined {
            payer, resolver, stack,
        }) = &row.kind else { continue };
        if *resolver != entry.id { continue; }
        if declined || row.cause.is_none() || row.cause != entry.public_announcement
            || entry.object.targets != [crate::game::wire::Target::Stack { stack: *stack }]
            || !scheduler::stack(state).iter().any(|spell| spell.id == *stack
                && spell.object.kind == scheduler::StackKind::Spell && spell.object.controller == *payer)
        {
            return Err(invalid_state("Invalid retarget payment decline receipt"));
        }
        declined = true;
    }
    Ok(declined)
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
    pub(crate) fn prepare_flexible(
        entry: &StackEntry, path: InstructionPath, cost: crate::game::artifacts::instruction::FlexibleManaPrice,
    ) -> Result<Self, Error> {
        use crate::game::artifacts::instruction::FlexibleManaPrice;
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

    /// Prepare a suspendable prompt for `Operation::OfferOptionalManaPayment`.
    /// Returns `Ok(None)` if the bound payer is no longer in the game or its target departed.
    /// Fails closed on zero prices, both empty `then_body` and `else_body`, invalid operands,
    /// or multi-payer sets.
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
        if then_body.is_empty() && else_body.is_empty() {
            return Err(Error::new(
                ErrorCode::InvalidArtifact,
                "optional mana payment requires a non-empty then or else body",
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
        if let Operation::OfferFlexibleManaPayment { cost, .. } = path::operation_at(catalog, entry, &self.path)? {
            if *self != Self::prepare_flexible(entry, self.path.clone(), *cost)? {
                return Err(invalid_state("Flexible mana payment changed its authored cost or payer"));
            }
            return Ok(());
        }
        if path::operation_at(catalog, entry, &self.path)?.is_retarget_payment()
            && retarget_declined(state, entry)?
        {
            return Err(invalid_state("Already declined retarget payment cannot be restored"));
        }
        let Operation::OfferOptionalManaPayment {
            payer,
            price,
            then_body,
            else_body,
        } = path::operation_at(catalog, entry, &self.path)?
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
    /// (`InstructionBranch::Else`) on decline, advances to the next sibling if
    /// the selected branch is empty, or completes with `Applied` (when paid) /
    /// `Skipped` (when declined).
    #[allow(dead_code)]
    pub(crate) fn resume(
        self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        selection: &Selection,
    ) -> Result<EffectProgress, Error> {
        let actual = path::operation_at(catalog, entry, &self.path)?;
        if let Operation::OfferFlexibleManaPayment { .. } = actual {
            self.validate_operation(state, catalog, entry)?;
            if let ResolutionPaymentAnswer::Paid(spent) =
                actions::commit_resolution_mana(state, catalog, &self.request, selection)?
            {
                if self.request.life_cost != 0 {
                    events::pay_life_with_event(state, catalog, self.request.payer, self.request.life_cost, None, cause(entry))?
                        .ok_or_else(|| invalid_state("Flexible mana payment lacks its actual life debit"))?;
                }
                publish_optional_mana_paid(state, catalog, entry, self.request.payer, &RecipientRef::Controller, spent)?;
                let child = path::enter_branch(actual, &self.path, InstructionBranch::Then)?
                    .ok_or_else(|| invalid_state("Flexible mana payment lost its paid result"))?;
                return execute_v4_path(state, catalog, entry, child);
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
        let outcome = self.commit_payment(state, catalog, entry, payer, price, selection)?;
        if actual.is_upkeep_loss_payment() && outcome == OptionalManaOutcome::Declined {
            if self.request.payer != entry.object.controller || !self.path.children().is_empty() {
                return Err(invalid_state("upkeep payment lost its original controller or instruction"));
            }
            return Ok(EffectProgress::Complete(InstructionOutcome::ControllerLoses));
        }
        if actual.is_retarget_payment() && outcome == OptionalManaOutcome::Declined {
            let [crate::game::wire::Target::Stack { stack }] = entry.object.targets.as_slice()
                else { return Err(invalid_state("Retarget payment lost its stack target")); };
            let announcement = entry.public_announcement
                .ok_or_else(|| invalid_state("Retarget payment lost its announcement"))?;
            events::emit_caused(state, announcement, events::EventKind::Scheduler(
                crate::game::scheduler::SchedulerEvent::RetargetPaymentDeclined {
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
            return execute_v4_path(state, catalog, entry, child);
        }
        if let Some(next) = path::after_child_commit(catalog, entry, &self.path)? {
            return execute_v4_path(state, catalog, entry, next);
        }
        Ok(completed(matches!(outcome, OptionalManaOutcome::Paid)))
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
    fn optional_mana_empty_then_pays_declines_and_rejects_both_empty() {
        use crate::game::artifacts::{
            AbilityKind, CardDefinition, CardProvenance, CardType, ManaColor, TriggerEvent,
            fixture_ability, fixture_catalog_v6,
        };
        use crate::game::state::{Fixture, FixtureCard, FixturePlayer, GameConfig, Zone};
        use crate::game::wire::{ChoiceInput, ChoiceValue};

        const SOURCE_ID: &str = "61000000-0000-0000-0000-000000000001";
        let controller = SeatId(0);
        let pin = "4".repeat(64);
        let price = ManaCost {
            generic: 1,
            colored: [0; 6],
        };
        let else_body = vec![Operation::SacrificeSource];
        let op = Operation::OfferOptionalManaPayment {
            payer: RecipientRef::Controller,
            price: price.clone(),
            then_body: Vec::new(),
            else_body: else_body.clone(),
        };
        let catalog = fixture_catalog_v6(vec![CardDefinition {
            id: SOURCE_ID.into(),
            name: "Upkeep Source".into(),
            card_types: vec![CardType::Enchantment],
            world: false,
            legendary: false,
            snow: false,
            basic: false,
            token: false,
            subtypes: Vec::new(),
            power: None,
            toughness: None,
            keywords: Vec::new(),
            colors: vec![ManaColor::White],
            color_identity: vec![ManaColor::White],
            mana_cost: Some(ManaCost {
                generic: 1,
                colored: [1, 0, 0, 0, 0, 0],
            }),
            aura_enchant: None,
            abilities: vec![
                fixture_ability(format!("{SOURCE_ID}:spell"), AbilityKind::Spell, Vec::new(), Vec::new()),
                fixture_ability(
                    format!("{SOURCE_ID}:trigger"),
                    AbilityKind::Triggered {
                        event: TriggerEvent::SelfEnteredBattlefield,
                    },
                    Vec::new(),
                    vec![op],
                ),
            ],
            source: CardProvenance {
                oracle_source_hash: pin.clone(),
                rulings_source_hash: pin.clone(),
                card_program_fingerprint: pin,
                commander_legal: true,
            },
            saga_final_chapter: None,
            layout: Default::default(),
            secondary_face: None,
        }])
        .unwrap();

        let make_state = || {
            let mut state = State::from_fixture(
                &catalog,
                Fixture {
                    game_id: "optional-mana-empty-then-test".into(),
                    seed: 19,
                    first_player: controller,
                    config: GameConfig::default(),
                    players: vec![
                        FixturePlayer {
                            label: "Controller".into(),
                            life: 40,
                        },
                        FixturePlayer {
                            label: "Opponent".into(),
                            life: 40,
                        },
                    ],
                    cards: vec![FixtureCard {
                        definition: SOURCE_ID.into(),
                        owner: controller,
                        controller,
                        zone: Zone::Battlefield,
                        tapped: false,
                        commander: false,
                    }],
                },
            )
            .unwrap();
            let source_id = state.objects_in(controller, Zone::Battlefield)[0];
            let source_ref = state.card(source_id).unwrap().reference();
            let entry = StackEntry {
                id: StackId(8),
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
                    controller,
                    kind: StackKind::TriggeredAbility,
                    source: Some(source_ref),
                    program: ProgramRef {
                        card: SOURCE_ID.into(),
                        ability: Some(format!("{SOURCE_ID}:trigger")),
                    },
                    targets: Vec::new(),
                },
                instruction: 0,
                targets_checked: true,
                reflexive_body: Vec::new(),
                reflexive_paid_x: None,
            };
            state.scheduler.stack.push(entry.clone());
            state.set_mana(controller, [0, 0, 0, 0, 0, 1]).unwrap();
            (state, source_ref, entry)
        };

        let answer = |id: &str| Selection {
            choices: vec![ChoiceInput {
                slot: "resolution_payment".into(),
                values: vec![ChoiceValue::Option { id: id.into() }],
            }],
        };

        let root = InstructionPath::flat(0).unwrap();

        // Both empty branches must remain strictly rejected.
        let (state_both_empty, _, entry_both_empty) = make_state();
        assert_eq!(
            OptionalManaRequest::prepare(
                &state_both_empty,
                &entry_both_empty,
                root.clone(),
                &RecipientRef::Controller,
                &price,
                &[],
                &[],
            )
            .unwrap_err()
            .code,
            ErrorCode::InvalidArtifact
        );

        // Paying with empty then_body consumes mana, keeps source, and completes Applied.
        let (mut paid_state, paid_source, paid_entry) = make_state();
        let paid_req = OptionalManaRequest::prepare(
            &paid_state,
            &paid_entry,
            root.clone(),
            &RecipientRef::Controller,
            &price,
            &[],
            &else_body,
        )
        .unwrap()
        .unwrap();
        paid_req
            .validate_operation(&paid_state, &catalog, &paid_entry)
            .unwrap();
        let encoded = serde_json::to_value(&paid_req).unwrap();
        assert_eq!(
            serde_json::from_value::<OptionalManaRequest>(encoded).unwrap(),
            paid_req
        );
        let paid_progress = paid_req
            .resume(&mut paid_state, &catalog, &paid_entry, &answer("pay"))
            .unwrap();
        assert!(matches!(
            paid_progress,
            EffectProgress::Complete(InstructionOutcome::Applied)
        ));
        assert_eq!(paid_state.player(controller).unwrap().mana, [0; 6]);
        assert!(paid_state.object(paid_source).is_ok());

        // Declining with empty then_body leaves mana unspent and executes else_body.
        let (mut declined_state, declined_source, declined_entry) = make_state();
        let declined_req = OptionalManaRequest::prepare(
            &declined_state,
            &declined_entry,
            root,
            &RecipientRef::Controller,
            &price,
            &[],
            &else_body,
        )
        .unwrap()
        .unwrap();
        declined_req
            .validate_operation(&declined_state, &catalog, &declined_entry)
            .unwrap();
        let declined_progress = declined_req
            .resume(&mut declined_state, &catalog, &declined_entry, &answer("decline"))
            .unwrap();
        assert!(matches!(
            declined_progress,
            EffectProgress::Complete(InstructionOutcome::Applied)
        ));
        assert_eq!(declined_state.player(controller).unwrap().mana, [0, 0, 0, 0, 0, 1]);
        assert!(declined_state.object(declined_source).is_err());
    }
}
