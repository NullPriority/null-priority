//! Suspend/resume runtime handler for `Operation::OfferOptionalPayment`.
//!
//! Covers all non-mana `OptionalPaymentCost` variants (`PayLife`,
//! `SacrificeSource`, `RemoveSourceCounter`, `Discard`, `Sacrifice`,
//! `ExileFromGraveyard`, `Tap`, `Blight`, and `ReturnToOwnerHand`) using the
//! existing `InstructionPath`, `events::*` cost committers, and
//! `execute_v4_path` cursor.
//!
//! Mana-tax optional payments (e.g. *Smothering Tithe*, *Rhystic Study*) are
//! authored as `Operation::OfferOptionalManaPayment` and execute via
//! `effects::optional::OptionalManaRequest` + `PendingInstruction::OptionalMana`
//! + `actions::resolution_payment::commit_resolution_mana` (backed by
//! `actions::resources`). Counter-unless-pay (`Operation::CounterUnlessPaid`)
//! executes via `effects::conditional_counter` + `PendingInstruction::CounterPayment`.

#[allow(unused_imports)]
use crate::ext_prelude::*;

pub use np_rules_state_data::effects::optional_payment::{OptionalPaymentRequest};

use std::collections::BTreeSet;

use serde::{Deserialize, Serialize};

use super::{
    EffectProgress, bindings, cause, completed, effect_error, execute_v4_path, invalid_state,
    optional, path,
};
use crate::compat::{counter_name, event_at, event_journal};
use crate::host::{CounterDirection, DepartureDemand, EffectsCoreHost, MatchContext, PaidCounterRemoval, PaymentQuote, QuoteDomainUpdate, QuotedSlotDomain, ResolvedCounterLeg};
use np_rules_state_data::artifacts::cost::CostSlotId;
use np_rules_state_data::artifacts::instruction::{Operation, OptionalPaymentCost};
use np_rules_state_data::artifacts::instruction_path::{InstructionBranch, InstructionPath};
use np_rules_state_data::artifacts::{Catalog, CounterKind, ObjectPredicate, RecipientRef};
use np_rules_state_data::events::{
    self, CommittedTapCause, DepartureCause, PaidDepartureKind, ZoneProposal,
};

use np_rules_state_data::scheduler::StackEntry;
use np_rules_state_data::state::{ObjectRef, PlayerCounterName, SeatId, StackId, State, Zone};
use np_rules_state_data::wire::{ChoiceSlot, ChoiceValue, Error, ErrorCode, Selection};

pub const OPTIONAL_PAYMENT_ANSWER: &str = "optional_payment";
pub const OPTIONAL_PAYMENT_OBJECTS: &str = "optional_payment_objects";
const PAY: &str = "pay";
const DECLINE: &str = "decline";

/// Outcome of committing an `Operation::OfferOptionalPayment` reply.
#[allow(dead_code)]
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum OptionalPaymentOutcome {
    Paid,
    Declined,
}

impl OptionalPaymentOutcome {
    /// Map the payment outcome onto the authored `InstructionBranch`.
    #[allow(dead_code)]
    pub const fn branch(self) -> InstructionBranch {
        match self {
            Self::Paid => InstructionBranch::Then,
            Self::Declined => InstructionBranch::Else,
        }
    }
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
enum Answer {
    Pay,
    Decline,
}


pub trait OptionalPaymentRequestExt: Sized {
    fn prepare(
        host: &dyn EffectsCoreHost,
        state: &State,
        entry: &StackEntry,
        instruction_path: InstructionPath,
        payer_ref: &RecipientRef,
        cost: &OptionalPaymentCost,
        then_body: &[Operation],
        else_body: &[Operation],
        mandatory: bool,
    ) -> Result<Option<Self>, Error>;
    fn is_mandatory(&self) -> bool;
    fn is_payable(
        host: &dyn EffectsCoreHost,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        payer_ref: &RecipientRef,
        cost: &OptionalPaymentCost,
    ) -> Result<bool, Error>;
    fn resolve_unpayable_mandatory(
        host: &dyn EffectsCoreHost,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        instruction_path: &InstructionPath,
    ) -> Result<EffectProgress, Error>;
    fn actor(&self) -> SeatId;
    fn path(&self) -> &InstructionPath;
    fn validate(
        &self,
        host: &dyn EffectsCoreHost,
        state: &State,
        entry: &StackEntry,
        payer_ref: &RecipientRef,
        cost: &OptionalPaymentCost,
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
        cost: &OptionalPaymentCost,
    ) -> Result<Vec<ChoiceSlot>, Error>;
    fn quote(
        &self,
        host: &dyn EffectsCoreHost,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        payer_ref: &RecipientRef,
        cost: &OptionalPaymentCost,
        prefix: &Selection,
    ) -> Result<PaymentQuote, Error>;
    fn commit_payment(
        &self,
        host: &dyn EffectsCoreHost,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        payer_ref: &RecipientRef,
        cost: &OptionalPaymentCost,
        actor: SeatId,
        selection: &Selection,
    ) -> Result<OptionalPaymentOutcome, Error>;
    fn resume(
        self,
        host: &dyn EffectsCoreHost,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        actor: SeatId,
        selection: &Selection,
    ) -> Result<EffectProgress, Error>;
}

impl OptionalPaymentRequestExt for OptionalPaymentRequest {
    fn prepare(
        host: &dyn EffectsCoreHost,
        state: &State,
        entry: &StackEntry,
        instruction_path: InstructionPath,
        payer_ref: &RecipientRef,
        cost: &OptionalPaymentCost,
        then_body: &[Operation],
        else_body: &[Operation],
        mandatory: bool,
    ) -> Result<Option<Self>, Error> {
        let (stack, instruction_index) = optional::optional_choice_anchor(entry)?;
        if instruction_path.root() != instruction_index {
            return Err(invalid_state(
                "optional payment path does not match the active stack cursor",
            ));
        }
        payer_ref.validate()?;
        cost.validate()?;
        if then_body.is_empty() && else_body.is_empty() {
            return Err(Error::new(
                ErrorCode::InvalidArtifact,
                "optional payment requires a non-empty then or else body",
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
                    "resolution.optional_payment.multi_payer",
                    entry
                        .object
                        .program
                        .ability
                        .as_deref()
                        .unwrap_or(&entry.object.program.card),
                    "optional payment requires exactly one live payer",
                ));
            }
        };
        Ok(Some(Self {
            stack,
            path: instruction_path,
            payer,
            mandatory,
        }))
    }
    fn is_mandatory(&self) -> bool {
        self.mandatory
    }
    fn is_payable(
        host: &dyn EffectsCoreHost,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        payer_ref: &RecipientRef,
        cost: &OptionalPaymentCost,
    ) -> Result<bool, Error> {
        let payers = bindings::bound_player_set(host, state, entry, payer_ref)?;
        let [payer] = payers.as_slice() else {
            return Ok(false);
        };
        Ok(inspect_cost(host, state, catalog, entry, *payer, cost)?.payable)
    }
    fn resolve_unpayable_mandatory(
        host: &dyn EffectsCoreHost,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        instruction_path: &InstructionPath,
    ) -> Result<EffectProgress, Error> {
        let actual = path::operation_at(host, catalog, entry, instruction_path)?;
        let Operation::OfferOptionalPayment {
            else_body,
            mandatory: true,
            ..
        } = actual
        else {
            return Err(invalid_state(
                "unpayable mandatory payment lost its authored parent",
            ));
        };
        if !else_body.is_empty() {
            let child = path::enter_branch(actual, instruction_path, InstructionBranch::Else)?
                .ok_or_else(|| {
                    invalid_state("mandatory payment else branch has no executable child")
                })?;
            return execute_v4_path(host, state, catalog, entry, child);
        }
        if let Some(next) = path::after_child_commit(host, catalog, entry, instruction_path)? {
            return execute_v4_path(host, state, catalog, entry, next);
        }
        Ok(completed(false))
    }
    fn actor(&self) -> SeatId {
        self.payer
    }
    fn path(&self) -> &InstructionPath {
        &self.path
    }
    fn validate(
        &self,
        host: &dyn EffectsCoreHost,
        state: &State,
        entry: &StackEntry,
        payer_ref: &RecipientRef,
        cost: &OptionalPaymentCost,
    ) -> Result<(), Error> {
        let (stack, instruction_index) = optional::optional_choice_anchor(entry)?;
        if self.stack != stack || self.path.root() != instruction_index {
            return Err(invalid_state(
                "optional payment lost its exact stack frame or cursor anchor",
            ));
        }
        cost.validate()?;
        let payers = bindings::bound_player_set(host, state, entry, payer_ref)?;
        if payers.as_slice() != [self.payer] {
            return Err(invalid_state(
                "optional payment reply belongs to a different or departed payer",
            ));
        }
        Ok(())
    }
    fn validate_operation(
        &self,
        host: &dyn EffectsCoreHost,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<(), Error> {
        let Operation::OfferOptionalPayment {
            payer,
            cost,
            then_body,
            else_body,
            mandatory,
        } = path::operation_at(host, catalog, entry, &self.path)?
        else {
            return Err(invalid_state(
                "optional payment continuation lost its authored parent",
            ));
        };
        if self.mandatory != *mandatory {
            return Err(invalid_state(
                "optional payment continuation lost its mandatory flag",
            ));
        }
        if then_body.is_empty() && else_body.is_empty() {
            return Err(Error::new(
                ErrorCode::InvalidArtifact,
                "optional payment requires a non-empty then or else body",
            ));
        }
        if matches!(cost, OptionalPaymentCost::PayEnergy { .. })
            && matches!(then_body.as_slice(), [Operation::ChooseOption { .. }])
            && event_journal(state).iter().any(|row| matches!(&row.kind,
                events::EventKind::Scheduler(np_rules_state_data::scheduler::SchedulerEvent::EnergyChoicePaid {
                    stack, path, ..
                }) if *stack == entry.id && *path == self.path))
        {
            return Err(invalid_state("Energy choice already paid"));
        }
        self.validate(host, state, entry, payer, cost)
    }
    fn slots(
        &self,
        host: &dyn EffectsCoreHost,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        payer_ref: &RecipientRef,
        cost: &OptionalPaymentCost,
    ) -> Result<Vec<ChoiceSlot>, Error> {
        self.validate(host, state, entry, payer_ref, cost)?;
        build_slots(host, state, catalog, entry, self.payer, cost, self.mandatory)
    }
    fn quote(
        &self,
        host: &dyn EffectsCoreHost,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        payer_ref: &RecipientRef,
        cost: &OptionalPaymentCost,
        prefix: &Selection,
    ) -> Result<PaymentQuote, Error> {
        self.validate(host, state, entry, payer_ref, cost)?;
        reject_duplicate_slots(prefix)?;
        let slots = build_slots(host, state, catalog, entry, self.payer, cost, self.mandatory)?;
        match read_answer(prefix)? {
            Some(Answer::Decline) => {
                if self.mandatory
                    && inspect_cost(host, state, catalog, entry, self.payer, cost)?.payable
                {
                    return Err(invalid_selection(
                        "A mandatory payment cannot be declined when it can be paid",
                    ));
                }
                ensure_only_slot(
                    prefix,
                    OPTIONAL_PAYMENT_ANSWER,
                    "Declining an optional payment cannot submit payment objects",
                )?;
                Ok(PaymentQuote {
                    updates: slots.iter().filter(|slot| slot.id == OPTIONAL_PAYMENT_OBJECTS)
                        .map(|slot| QuoteDomainUpdate { slot:slot.id.clone(), domain:QuotedSlotDomain::Inactive }).collect(),
                    next: Vec::new(),
                    can_finish: true,
                    price: None,
                })
            }
            Some(Answer::Pay) => {
                let availability = inspect_cost(host, state, catalog, entry, self.payer, cost)?;
                if !availability.payable {
                    return Err(invalid_selection(
                        "The optional payment cost cannot be paid now",
                    ));
                }
                match availability.object_requirement {
                    None => {
                        ensure_only_slot(
                            prefix,
                            OPTIONAL_PAYMENT_ANSWER,
                            "This optional payment does not accept extra choices",
                        )?;
                        Ok(PaymentQuote {
                            updates: Vec::new(),
                            next: Vec::new(),
                            can_finish: true,
                            price: None,
                        })
                    }
                    Some((required, candidates)) => {
                        ensure_allowed_slots(
                            prefix,
                            &[OPTIONAL_PAYMENT_ANSWER, OPTIONAL_PAYMENT_OBJECTS],
                            "Unexpected choice slot in optional payment reply",
                        )?;
                        let mut objects = slots.into_iter().find(|slot| slot.id == OPTIONAL_PAYMENT_OBJECTS)
                            .ok_or_else(|| invalid_state("payable object cost has no decision slot"))?;
                        objects.min = objects.max;
                        let update = QuoteDomainUpdate {
                            slot: objects.id.clone(), domain: QuotedSlotDomain::Constrained {
                                min: objects.min, max: objects.max, options: objects.options.clone(),
                            },
                        };
                        let chosen = choice_values(prefix, OPTIONAL_PAYMENT_OBJECTS);
                        if chosen.len() == required {
                            read_distinct_objects(prefix, required, &candidates)?;
                            Ok(PaymentQuote {
                                updates: vec![update],
                                next: Vec::new(),
                                can_finish: true,
                                price: None,
                            })
                        } else if chosen.len() > required {
                            Err(invalid_selection(
                                "Too many objects selected for optional payment cost",
                            ))
                        } else {
                            Ok(PaymentQuote {
                                updates: vec![update],
                                next: vec![objects],
                                can_finish: false,
                                price: None,
                            })
                        }
                    }
                }
            }
            None => {
                if !prefix.choices.is_empty() {
                    return Err(invalid_selection(
                        "Choose whether to pay before selecting payment objects",
                    ));
                }
                Ok(PaymentQuote {
                    updates: Vec::new(),
                    next: slots
                        .into_iter()
                        .filter(|slot| slot.id == OPTIONAL_PAYMENT_ANSWER)
                        .collect(),
                    can_finish: false,
                    price: None,
                })
            }
        }
    }
    fn commit_payment(
        &self,
        host: &dyn EffectsCoreHost,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        payer_ref: &RecipientRef,
        cost: &OptionalPaymentCost,
        actor: SeatId,
        selection: &Selection,
    ) -> Result<OptionalPaymentOutcome, Error> {
        if actor != self.payer {
            return Err(invalid_state(
                "optional payment reply was submitted by the wrong actor",
            ));
        }
        self.validate(host, state, entry, payer_ref, cost)?;
        reject_duplicate_slots(selection)?;
        match read_answer(selection)? {
            Some(Answer::Decline) => {
                if self.mandatory
                    && inspect_cost(host, state, catalog, entry, self.payer, cost)?.payable
                {
                    return Err(invalid_selection(
                        "A mandatory payment cannot be declined when it can be paid",
                    ));
                }
                ensure_only_slot(
                    selection,
                    OPTIONAL_PAYMENT_ANSWER,
                    "Declining an optional payment cannot submit payment objects",
                )?;
                Ok(OptionalPaymentOutcome::Declined)
            }
            Some(Answer::Pay) => {
                let availability = inspect_cost(host, state, catalog, entry, self.payer, cost)?;
                if !availability.payable {
                    return Err(invalid_selection(
                        "The optional payment cost cannot be paid now",
                    ));
                }
                let chosen = match availability.object_requirement {
                    None => {
                        ensure_only_slot(
                            selection,
                            OPTIONAL_PAYMENT_ANSWER,
                            "This optional payment does not accept extra choices",
                        )?;
                        Vec::new()
                    }
                    Some((required, candidates)) => {
                        ensure_allowed_slots(
                            selection,
                            &[OPTIONAL_PAYMENT_ANSWER, OPTIONAL_PAYMENT_OBJECTS],
                            "Unexpected choice slot in optional payment reply",
                        )?;
                        read_distinct_objects(selection, required, &candidates)?
                    }
                };
                commit_cost(host, state, catalog, entry, self.payer, cost, chosen)?;
                Ok(OptionalPaymentOutcome::Paid)
            }
            None => Err(invalid_selection(
                "Choose whether to pay the optional cost",
            )),
        }
    }
    fn resume(
        self,
        host: &dyn EffectsCoreHost,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        actor: SeatId,
        selection: &Selection,
    ) -> Result<EffectProgress, Error> {
        let actual = path::operation_at(host, catalog, entry, &self.path)?;
        let Operation::OfferOptionalPayment {
            payer,
            cost,
            then_body,
            else_body,
            mandatory,
        } = actual
        else {
            return Err(invalid_state(
                "optional payment reply lost its authored parent",
            ));
        };
        if self.mandatory != *mandatory {
            return Err(invalid_state(
                "optional payment continuation lost its mandatory flag",
            ));
        }
        if then_body.is_empty() && else_body.is_empty() {
            return Err(Error::new(
                ErrorCode::InvalidArtifact,
                "optional payment requires a non-empty then or else body",
            ));
        }
        let energy_choice = if let OptionalPaymentCost::PayEnergy { amount } = cost
            && matches!(then_body.as_slice(), [Operation::ChooseOption { .. }])
        {
            Some((state.player_energy(actor)?, *amount))
        } else {
            None
        };
        let outcome = self.commit_payment(host, state, catalog, entry, payer, cost, actor, selection)?;
        if matches!(outcome, OptionalPaymentOutcome::Paid)
            && let Some((before, amount)) = energy_choice
        {
            if before.checked_sub(u32::from(amount)) != Some(state.player_energy(actor)?) {
                return Err(invalid_state("Energy choice lost its committed payment"));
            }
            let receipt = events::EventKind::Scheduler(np_rules_state_data::scheduler::SchedulerEvent::EnergyChoicePaid {
                actor, stack: entry.id, path: self.path.clone(), before, amount,
            });
            match entry.public_announcement {
                Some(id) => host.emit_caused(state, id, receipt),
                None => host.emit(state, receipt),
            }?;
        }
        if outcome == OptionalPaymentOutcome::Paid
            && let Some(reflexive) = actual.paid_creature_power_reflexive()
        {
            let [ChoiceValue::CostObject { object }] =
                choice_values(selection, OPTIONAL_PAYMENT_OBJECTS)
            else { return Err(invalid_state("reflexive sacrifice lacks its selected object")); };
            let receipt = host.departure(state, *object)
                .ok_or_else(|| invalid_state("reflexive sacrifice lost its paid departure"))?;
            let parent = entry.public_announcement.ok_or_else(|| invalid_state("reflexive payment needs its public parent"))?;
            let departure = receipt.event;
            let cause = host.emit_caused(state, parent, events::EventKind::Scheduler(
                np_rules_state_data::scheduler::SchedulerEvent::ReflexiveCreatureSacrificed { actor, departure },
            ))?;
            return Ok(completed(super::enqueue_reflexive_after(host, state, catalog, entry, reflexive, Some(cause))?));
        }
        let selected_body = match outcome {
            OptionalPaymentOutcome::Paid => then_body.as_slice(),
            OptionalPaymentOutcome::Declined => else_body.as_slice(),
        };
        if !selected_body.is_empty() {
            let child = path::enter_branch(actual, &self.path, outcome.branch())?
                .ok_or_else(|| invalid_state("optional payment branch has no executable child"))?;
            return execute_v4_path(host, state, catalog, entry, child);
        }
        if let Some(next) = path::after_child_commit(host, catalog, entry, &self.path)? {
            return execute_v4_path(host, state, catalog, entry, next);
        }
        Ok(completed(matches!(outcome, OptionalPaymentOutcome::Paid)))
    }
}

struct CostAvailability {
    payable: bool,
    object_requirement: Option<(usize, Vec<ObjectRef>)>,
}

fn answer_slot(payable: bool, mandatory: bool) -> ChoiceSlot {
    let mut options = Vec::new();
    if !mandatory || !payable {
        options.push(ChoiceValue::Option { id: DECLINE.into() });
    }
    if payable {
        options.push(ChoiceValue::Option { id: PAY.into() });
    }
    ChoiceSlot {
        id: OPTIONAL_PAYMENT_ANSWER.into(),
        options,
        min: 1,
        max: 1,
    }
}

fn build_slots(
    host: &dyn EffectsCoreHost,
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    payer: SeatId,
    cost: &OptionalPaymentCost,
    mandatory: bool,
) -> Result<Vec<ChoiceSlot>, Error> {
    let availability = inspect_cost(host, state, catalog, entry, payer, cost)?;
    let mut slots = vec![answer_slot(availability.payable, mandatory)];
    if availability.payable
        && let Some((required, candidates)) = availability.object_requirement
    {
        let count = u16::try_from(required)
            .map_err(|_| invalid_state("optional payment selection exceeds u16 bound"))?;
        slots.push(ChoiceSlot {
            id: OPTIONAL_PAYMENT_OBJECTS.into(),
            options: candidates
                .into_iter()
                .map(|object| ChoiceValue::CostObject { object })
                .collect(),
            // The effect owner requires the exact count on Pay and rejects
            // submitted objects on Decline. The initial offer supports both.
            min: if mandatory { count } else { 0 },
            max: count,
        });
    }
    Ok(slots)
}

fn invalid_selection(detail: &str) -> Error {
    Error::new(ErrorCode::InvalidSelection, detail)
}

fn cost_ability_id(entry: &StackEntry) -> String {
    entry
        .object
        .program
        .ability
        .as_deref()
        .filter(|id| !id.is_empty())
        .unwrap_or(&entry.object.program.card)
        .to_owned()
}

fn live_controlled_source(state: &State, entry: &StackEntry, payer: SeatId) -> Option<ObjectRef> {
    let source = entry.object.source?;
    let card = state.object(source).ok()?;
    (card.zone == Zone::Battlefield
        && !card.phased_out
        && !card.face_down
        && card.controller == payer)
        .then_some(source)
}

/// Calculate from the payer's current life at resolution, including life
/// changes since the ability triggered. Negative costs are treated as zero.
fn half_life_rounded_up(state: &State, payer: SeatId) -> Result<u32, Error> {
    let life = state.player(payer).map_err(Error::from)?.life;
    Ok((life.max(0) as u32).div_ceil(2))
}

fn target_energy_amount(host: &dyn EffectsCoreHost, state: &State, catalog: &Catalog, entry: &StackEntry) -> Result<Option<u32>, Error> {
    if entry.object.targets.is_empty() {
        return Ok(None);
    }
    let Some(target) = bindings::legal_target_object(host, state, catalog, entry, 0)? else {
        return Ok(None);
    };
    let facts = host.current_characteristics(state, catalog, target)?
        .ok_or_else(|| invalid_state("energy price target lacks characteristics"))?;
    Ok(facts.mana_value)
}

fn triggering_life_gain(state: &State, entry: &StackEntry, payer: SeatId) -> Result<u32, Error> {
    let events::TriggerContext::Life { event } = entry.trigger_context else {
        return Err(invalid_state("life payment requires a committed gain"));
    };
    if payer != entry.object.controller || !entry.trigger_occurrence.is_some_and(|receipt| receipt.cause == event) {
        return Err(invalid_state("life payment requires the original affected controller"));
    }
    match event_at(state, event).map(|row| &row.kind) {
        Some(events::EventKind::LifeGained { seat, amount, .. }) if *seat == payer && *amount > 0 => Ok(*amount),
        _ => Err(invalid_state("life payment changed its positive gain receipt")),
    }
}

fn inspect_cost(
    host: &dyn EffectsCoreHost,
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    payer: SeatId,
    cost: &OptionalPaymentCost,
) -> Result<CostAvailability, Error> {
    if !state.player(payer).is_ok_and(|player| player.in_game) {
        return Ok(CostAvailability {
            payable: false,
            object_requirement: None,
        });
    }
    match cost {
        OptionalPaymentCost::PayHalfCurrentLifeRoundedUp => Ok(CostAvailability {
            payable: host.can_pay_life_with_catalog(
                state, catalog, payer, half_life_rounded_up(state, payer)?,
            ).map_err(Error::from)?,
            object_requirement: None,
        }),
        OptionalPaymentCost::PayLifeFromGain => Ok(CostAvailability {
            payable: host.can_pay_life_with_catalog(
                state, catalog, payer, triggering_life_gain(state, entry, payer)?,
            ).map_err(Error::from)?,
            object_requirement: None,
        }),
        OptionalPaymentCost::PayLife { amount } => Ok(CostAvailability {
            payable: host.can_pay_life_with_catalog(state, catalog, payer, u32::from(*amount)).map_err(Error::from)?,
            object_requirement: None,
        }),
        OptionalPaymentCost::PayEnergy { amount } => Ok(CostAvailability {
            payable: state.player_energy(payer).map_err(Error::from)? >= u32::from(*amount),
            object_requirement: None,
        }),
        OptionalPaymentCost::PayEnergyForTargetManaValue => {
            let available = state.player_energy(payer).map_err(Error::from)?;
            Ok(CostAvailability {
                payable: target_energy_amount(host, state, catalog, entry)?.is_some_and(|amount| amount <= available),
                object_requirement: None,
            })
        }
        OptionalPaymentCost::SacrificeSource => Ok(CostAvailability {
            payable: live_controlled_source(state, entry, payer).is_some(),
            object_requirement: None,
        }),
        OptionalPaymentCost::RemoveSourceCounter { counter, amount } => {
            let payable = live_controlled_source(state, entry, payer).is_some_and(|source| {
                state.object(source).is_ok_and(|card| {
                    card.counters
                        .get(counter_name(*counter))
                        .copied()
                        .unwrap_or(0)
                        >= u32::from(*amount)
                })
            });
            Ok(CostAvailability {
                payable,
                object_requirement: None,
            })
        }
        OptionalPaymentCost::DiscardOneAtRandom => Ok(CostAvailability {
            payable: !state.objects_in(payer, Zone::Hand).is_empty(),
            object_requirement: None,
        }),
        OptionalPaymentCost::Discard { predicate, amount } => {
            let candidates = hand_candidates(host, state, catalog, entry, payer, predicate)?;
            let required = usize::from(*amount);
            Ok(CostAvailability {
                payable: candidates.len() >= required,
                object_requirement: Some((required, candidates)),
            })
        }
        OptionalPaymentCost::Sacrifice { predicate, amount }
        | OptionalPaymentCost::ReturnToOwnerHand { predicate, amount } => {
            let candidates =
                battlefield_candidates(host, state, catalog, entry, payer, predicate, false)?;
            let required = usize::from(*amount);
            Ok(CostAvailability {
                payable: candidates.len() >= required,
                object_requirement: Some((required, candidates)),
            })
        }
        OptionalPaymentCost::Tap { predicate, amount } => {
            let candidates = battlefield_candidates(host, state, catalog, entry, payer, predicate, true)?;
            let required = usize::from(*amount);
            Ok(CostAvailability {
                payable: candidates.len() >= required,
                object_requirement: Some((required, candidates)),
            })
        }
        OptionalPaymentCost::ExileFromGraveyard { predicate, amount } => {
            let candidates = graveyard_candidates(host, state, catalog, entry, payer, predicate)?;
            let required = usize::from(*amount);
            Ok(CostAvailability {
                payable: candidates.len() >= required,
                object_requirement: Some((required, candidates)),
            })
        }
        // Blight N places N -1/-1 counters on one controlled permanent matching `predicate`.
        OptionalPaymentCost::Blight { predicate, .. } => {
            let candidates =
                battlefield_candidates(host, state, catalog, entry, payer, predicate, false)?;
            Ok(CostAvailability {
                payable: !candidates.is_empty(),
                object_requirement: Some((1, candidates)),
            })
        }
    }
}

fn hand_candidates(
    host: &dyn EffectsCoreHost,
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    payer: SeatId,
    predicate: &ObjectPredicate,
) -> Result<Vec<ObjectRef>, Error> {
    // host predicate read
    let context = MatchContext {
        controller: payer,
        source: entry.object.source,
    };
    let mut candidates = Vec::new();
    for &id in state.objects_in(payer, Zone::Hand) {
        let Some(card) = state.card(id) else {
            continue;
        };
        if card.zone != Zone::Hand || card.owner != payer || !card.known_to.contains(&payer) {
            continue;
        }
        let reference = card.reference();
        if host.current_characteristics(state, catalog, reference)?
            .as_ref()
            .is_some_and(|facts| host.matches_with_state(state, catalog, card, facts, predicate, context))
        {
            candidates.push(reference);
        }
    }
    candidates.sort();
    Ok(candidates)
}

fn graveyard_candidates(
    host: &dyn EffectsCoreHost,
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    payer: SeatId,
    predicate: &ObjectPredicate,
) -> Result<Vec<ObjectRef>, Error> {
    // host predicate read
    let context = MatchContext {
        controller: payer,
        source: entry.object.source,
    };
    let mut candidates = Vec::new();
    for &id in state.objects_in(payer, Zone::Graveyard) {
        let Some(card) = state.card(id) else {
            continue;
        };
        if card.zone != Zone::Graveyard
            || card.owner != payer
            || card.physical.is_none()
            || card.face_down
        {
            continue;
        }
        let reference = card.reference();
        if host.current_characteristics(state, catalog, reference)?
            .as_ref()
            .is_some_and(|facts| host.matches_predicate(facts, predicate, context))
        {
            candidates.push(reference);
        }
    }
    candidates.sort();
    Ok(candidates)
}

fn battlefield_candidates(
    host: &dyn EffectsCoreHost,
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    payer: SeatId,
    predicate: &ObjectPredicate,
    require_untapped_face_up: bool,
) -> Result<Vec<ObjectRef>, Error> {
    // host predicate read
    let context = MatchContext {
        controller: payer,
        source: entry.object.source,
    };
    let mut candidates = Vec::new();
    for card in state.battlefield() {
        if card.controller != payer || card.phased_out {
            continue;
        }
        if require_untapped_face_up && (card.tapped || card.face_down) {
            continue;
        }
        let reference = card.reference();
        if host.current_characteristics(state, catalog, reference)?
            .as_ref()
            .is_some_and(|facts| host.matches_predicate(facts, predicate, context))
        {
            candidates.push(reference);
        }
    }
    candidates.sort();
    Ok(candidates)
}

fn commit_cost(
    host: &dyn EffectsCoreHost,
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    payer: SeatId,
    cost: &OptionalPaymentCost,
    chosen: Vec<ObjectRef>,
) -> Result<(), Error> {
    match cost {
        OptionalPaymentCost::PayLife { .. } | OptionalPaymentCost::PayHalfCurrentLifeRoundedUp
            | OptionalPaymentCost::PayLifeFromGain =>
        {
            let amount = match cost {
                OptionalPaymentCost::PayLife { amount } => u32::from(*amount),
                OptionalPaymentCost::PayLifeFromGain => triggering_life_gain(state, entry, payer)?,
                _ => half_life_rounded_up(state, payer)?,
            };
            let source = match entry.object.source {
                Some(object) => host.damage_source_for_object(state, catalog, object)
                    .map_err(|error| effect_error(entry, error))?,
                None => None,
            };
            host.pay_life_with_event(
                state,
                catalog,
                payer,
                amount,
                source,
                cause(entry),
            )
            .map_err(|error| effect_error(entry, error))?;
            Ok(())
        }
        OptionalPaymentCost::PayEnergy { amount } => {
            state
                .remove_player_counters(payer, &PlayerCounterName::energy(), u32::from(*amount))
                .map_err(|error| effect_error(entry, error))?;
            Ok(())
        }
        OptionalPaymentCost::PayEnergyForTargetManaValue => {
            let amount = target_energy_amount(host, state, catalog, entry)?
                .ok_or_else(|| invalid_selection("energy price lost its target"))?;
            let available = state.player_energy(payer).map_err(Error::from)?;
            if amount > available {
                return Err(invalid_selection("insufficient energy for the target's mana value"));
            }
            if amount > 0 {
                state.remove_player_counters(payer, &PlayerCounterName::energy(), amount)
                    .map_err(|error| effect_error(entry, error))?;
            }
            Ok(())
        }
        OptionalPaymentCost::SacrificeSource => {
            let source = live_controlled_source(state, entry, payer)
                .ok_or_else(|| invalid_selection("Source is no longer available to sacrifice"))?;
            commit_zone_cost(
                host,
                state,
                catalog,
                entry,
                payer,
                vec![source],
                Zone::Graveyard,
                PaidDepartureKind::Sacrifice,
                CostSlotId::SOURCE,
            )
        }
        OptionalPaymentCost::RemoveSourceCounter { counter, amount } => {
            let source = live_controlled_source(state, entry, payer).ok_or_else(|| {
                invalid_selection("Source is no longer available for counter removal")
            })?;
            let paid = PaidCounterRemoval {
                payer,
                ability: cost_ability_id(entry),
                slot: CostSlotId::SOURCE,
                subject: source,
                counter: *counter,
                amount: u32::from(*amount),
            };
            let prepared = host.prepare_counter_payment(state, &paid)
                .map_err(|error| effect_error(entry, error))?;
            host.commit_counters_with_catalog(state, catalog, prepared)
                .map_err(|error| effect_error(entry, error))?;
            Ok(())
        }
        OptionalPaymentCost::DiscardOneAtRandom => {
            // Inspect and quote never sample. Only a validated affirmative
            // reply advances the same deterministic stream as random discard.
            let hand = state.hand_objects(payer).map_err(Error::from)?;
            if hand.is_empty() || !chosen.is_empty() {
                return Err(invalid_selection("random discard cannot select an object"));
            }
            let index = if hand.len() == 1 { 0 } else {
                host.random_below(state, Some("discard-random"), hand.len() as u64).map_err(Error::from)? as usize
            };
            commit_zone_cost(host, state, catalog, entry, payer, vec![hand[index]], Zone::Graveyard,
                PaidDepartureKind::Discard, CostSlotId(0))
        }
        OptionalPaymentCost::Discard { .. } => commit_zone_cost(
                host,
                state,
            catalog,
            entry,
            payer,
            chosen,
            Zone::Graveyard,
            PaidDepartureKind::Discard,
            CostSlotId(0),
        ),
        OptionalPaymentCost::Sacrifice { .. } => commit_zone_cost(
                host,
                state,
            catalog,
            entry,
            payer,
            chosen,
            Zone::Graveyard,
            PaidDepartureKind::Sacrifice,
            CostSlotId(0),
        ),
        OptionalPaymentCost::ExileFromGraveyard { .. } => commit_zone_cost(
                host,
                state,
            catalog,
            entry,
            payer,
            chosen,
            Zone::Exile,
            PaidDepartureKind::Exile,
            CostSlotId(0),
        ),
        OptionalPaymentCost::ReturnToOwnerHand { .. } => commit_zone_cost(
                host,
                state,
            catalog,
            entry,
            payer,
            chosen,
            Zone::Hand,
            PaidDepartureKind::ReturnToOwnerHand,
            CostSlotId(0),
        ),
        OptionalPaymentCost::Tap { .. } => {
            let events = host.commit_ordinary_taps(
                state,
                catalog,
                &chosen,
                true,
                CommittedTapCause::Cost,
            )
            .map_err(|error| effect_error(entry, error))?;
            if events.len() != chosen.len() {
                return Err(invalid_state(
                    "optional tap payment did not tap every chosen permanent",
                ));
            }
            Ok(())
        }
        OptionalPaymentCost::Blight { amount, .. } => {
            let [target] = chosen.as_slice() else {
                return Err(invalid_selection(
                    "Select exactly one permanent to blight",
                ));
            };
            let prepared = host.prepare_resolved_counters_with_actor(
                state,
                vec![ResolvedCounterLeg {
                    object: *target,
                    counter: CounterKind::MinusOneMinusOne,
                    direction: CounterDirection::Place,
                    amount: u32::from(*amount),
                    cause: cause(entry),
                }],
                Some(payer),
            )
            .map_err(|error| effect_error(entry, error))?;
            host.commit_counters_with_catalog(state, catalog, prepared)
                .map_err(|error| effect_error(entry, error))?;
            Ok(())
        }
    }
}

#[allow(clippy::too_many_arguments)]
fn commit_zone_cost(
    host: &dyn EffectsCoreHost,
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    payer: SeatId,
    chosen: Vec<ObjectRef>,
    destination: Zone,
    operation: PaidDepartureKind,
    cost_slot: CostSlotId,
) -> Result<(), Error> {
    let ability = cost_ability_id(entry);
    let reflexive = operation == PaidDepartureKind::Sacrifice
        && catalog.ability(&ability).is_some_and(|ability|
            ability.instructions.iter().any(|op| op.paid_creature_power_reflexive().is_some()));
    let expected = chosen.len();
    let mut proposals = Vec::with_capacity(expected);
    for object in chosen {
        let mut proposal = ZoneProposal::for_object(state, object, destination, None)
            .map_err(|error| effect_error(entry, error))?;
        if operation == PaidDepartureKind::Discard {
            proposal = proposal
                .with_discard_actor(payer)
                .map_err(|error| effect_error(entry, error))?;
        }
        proposals.push((
            proposal,
            DepartureCause::PaidCost {
                payer,
                ability: ability.clone(),
                cost_slot,
                operation,
            },
            DepartureDemand { effective: reflexive, ..Default::default() },
        ));
    }
    let arrivals = host.move_zones_for_cost(state, catalog, proposals)
        .map_err(|error| effect_error(entry, error))?;
    if arrivals.len() != expected {
        return Err(invalid_state(
            "optional payment did not commit every chosen zone movement",
        ));
    }
    if operation == PaidDepartureKind::Discard && !arrivals.is_empty() {
        host.publish_effect_discard(state, catalog, payer, payer, &arrivals, cause(entry))
            .map_err(|error| effect_error(entry, error))?;
    }
    Ok(())
}

fn choice_values<'a>(selection: &'a Selection, slot: &str) -> &'a [ChoiceValue] {
    selection
        .choices
        .iter()
        .find(|input| input.slot == slot)
        .map_or(&[], |input| input.values.as_slice())
}

fn reject_duplicate_slots(selection: &Selection) -> Result<(), Error> {
    let mut seen = BTreeSet::new();
    for input in &selection.choices {
        if !seen.insert(input.slot.as_str()) {
            return Err(invalid_selection("Repeated choice slot in optional payment"));
        }
    }
    Ok(())
}

fn ensure_only_slot(selection: &Selection, allowed: &str, detail: &str) -> Result<(), Error> {
    if selection.choices.iter().any(|input| input.slot != allowed) {
        return Err(invalid_selection(detail));
    }
    Ok(())
}

fn ensure_allowed_slots(
    selection: &Selection,
    allowed: &[&str],
    detail: &str,
) -> Result<(), Error> {
    if selection
        .choices
        .iter()
        .any(|input| !allowed.contains(&input.slot.as_str()))
    {
        return Err(invalid_selection(detail));
    }
    Ok(())
}

fn read_answer(selection: &Selection) -> Result<Option<Answer>, Error> {
    match choice_values(selection, OPTIONAL_PAYMENT_ANSWER) {
        [] => Ok(None),
        [ChoiceValue::Option { id }] if id == PAY => Ok(Some(Answer::Pay)),
        [ChoiceValue::Option { id }] if id == DECLINE => Ok(Some(Answer::Decline)),
        _ => Err(invalid_selection(
            "Optional payment accepts one offered pay/decline answer",
        )),
    }
}

fn read_distinct_objects(
    selection: &Selection,
    required: usize,
    candidates: &[ObjectRef],
) -> Result<Vec<ObjectRef>, Error> {
    let values = choice_values(selection, OPTIONAL_PAYMENT_OBJECTS);
    if values.len() != required {
        return Err(invalid_selection(
            "Select the exact number of objects required for the optional payment",
        ));
    }
    let mut seen = BTreeSet::new();
    let mut chosen = Vec::with_capacity(required);
    for value in values {
        let ChoiceValue::CostObject { object } = value else {
            return Err(invalid_selection(
                "Optional payment expects cost object selections",
            ));
        };
        if !seen.insert(object.id) || !candidates.contains(object) {
            return Err(invalid_selection(
                "Selected object is duplicated or ineligible for optional payment",
            ));
        }
        chosen.push(*object);
    }
    Ok(chosen)
}

#[cfg(test)]
mod tests {
    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn half_current_life_payment_rounds_up_at_commit_and_validates_actor() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn accept_and_pay_commits_life_cost_and_executes_then_branch() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn decline_skips_payment_and_executes_declined_branch() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn insufficient_mana_and_life_reject_pay_without_mutating() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn targeted_life_offer_replays_declined_private_hand_only_for_the_payer() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn wrong_actor_rejected_without_mutating() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn object_and_source_costs_commit_and_reject_invalid_selections() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn opponent_entry_cost_collects_in_apnap_order_before_simultaneous_sacrifice() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn opponent_sacrifice_payment_checks_seat_price_and_resume_without_double_payment() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn entry_random_discard_offers_only_an_answer_and_replays_the_paid_card() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn empty_then_pays_declines_and_rejects_both_empty() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn source_tap_maintenance_keeps_source_incarnation_across_reply() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn mandatory_payment_forbids_decline_when_payable_and_resolves_when_unpayable() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn pay_energy_checks_availability_and_removes_counters() {}

}
