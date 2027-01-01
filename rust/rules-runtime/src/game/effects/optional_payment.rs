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

use std::collections::BTreeSet;

use serde::{Deserialize, Serialize};

use super::{
    EffectProgress, bindings, cause, completed, effect_error, execute_v4_path, invalid_state,
    optional, path,
};
use crate::game::actions::{PaymentQuote, QuoteDomainUpdate, QuotedSlotDomain};
use crate::game::artifacts::cost::CostSlotId;
use crate::game::artifacts::instruction::{Operation, OptionalPaymentCost};
use crate::game::artifacts::instruction_path::{InstructionBranch, InstructionPath};
use crate::game::artifacts::{Catalog, CounterKind, ObjectPredicate, RecipientRef};
use crate::game::events::{
    self, CommittedTapCause, CounterDirection, DepartureCause, DepartureDemand, PaidCounterRemoval,
    PaidDepartureKind, ResolvedCounterLeg, ZoneProposal,
};
use crate::game::layers::{self, CharacteristicRead, MatchContext, matches as predicate_matches};
use crate::game::scheduler::StackEntry;
use crate::game::state::{ObjectRef, PlayerCounterName, SeatId, StackId, State, Zone};
use crate::game::wire::{ChoiceSlot, ChoiceValue, Error, ErrorCode, Selection};

pub(crate) const OPTIONAL_PAYMENT_ANSWER: &str = "optional_payment";
pub(crate) const OPTIONAL_PAYMENT_OBJECTS: &str = "optional_payment_objects";
const PAY: &str = "pay";
const DECLINE: &str = "decline";

/// Outcome of committing an `Operation::OfferOptionalPayment` reply.
#[allow(dead_code)]
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub(crate) enum OptionalPaymentOutcome {
    Paid,
    Declined,
}

impl OptionalPaymentOutcome {
    /// Map the payment outcome onto the authored `InstructionBranch`.
    #[allow(dead_code)]
    pub(crate) const fn branch(self) -> InstructionBranch {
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

/// Held prompt state for `Operation::OfferOptionalPayment`.
/// Anchors the exact stack frame, `InstructionPath`, and authenticated payer
/// across suspend/resume.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct OptionalPaymentRequest {
    stack: StackId,
    path: InstructionPath,
    payer: SeatId,
    #[serde(default, skip_serializing_if = "std::ops::Not::not")]
    mandatory: bool,
}

impl OptionalPaymentRequest {
    /// Prepare a suspendable prompt for `Operation::OfferOptionalPayment`.
    /// Returns `Ok(None)` when the bound payer departed or no longer exists.
    /// Rejects invalid operands, both empty `then_body` and `else_body`,
    /// mismatched root paths, and multi-payer recipient sets without mutating state.
    #[allow(dead_code)]
    pub(crate) fn prepare(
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
        let payers = bindings::bound_player_set(state, entry, payer_ref)?;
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

    #[allow(dead_code)]
    pub(crate) fn is_mandatory(&self) -> bool {
        self.mandatory
    }

    /// Return whether the bound payer can currently pay `cost`.
    #[allow(dead_code)]
    pub(crate) fn is_payable(
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        payer_ref: &RecipientRef,
        cost: &OptionalPaymentCost,
    ) -> Result<bool, Error> {
        let payers = bindings::bound_player_set(state, entry, payer_ref)?;
        let [payer] = payers.as_slice() else {
            return Ok(false);
        };
        Ok(inspect_cost(state, catalog, entry, *payer, cost)?.payable)
    }

    /// Resolve a `mandatory: true` payment whose cost is currently unpayable:
    /// skips cost payment and `then_body`, runs `else_body` if present,
    /// otherwise advances to the next sibling or completes `Skipped`.
    #[allow(dead_code)]
    pub(crate) fn resolve_unpayable_mandatory(
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        instruction_path: &InstructionPath,
    ) -> Result<EffectProgress, Error> {
        let actual = path::operation_at(catalog, entry, instruction_path)?;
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
            return execute_v4_path(state, catalog, entry, child);
        }
        if let Some(next) = path::after_child_commit(catalog, entry, instruction_path)? {
            return execute_v4_path(state, catalog, entry, next);
        }
        Ok(completed(false))
    }

    #[allow(dead_code)]
    pub(crate) fn actor(&self) -> SeatId {
        self.payer
    }

    #[allow(dead_code)]
    pub(crate) fn path(&self) -> &InstructionPath {
        &self.path
    }

    /// Re-verify stack frame anchor, cursor root, valid cost, and live single payer.
    #[allow(dead_code)]
    pub(crate) fn validate(
        &self,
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
        let payers = bindings::bound_player_set(state, entry, payer_ref)?;
        if payers.as_slice() != [self.payer] {
            return Err(invalid_state(
                "optional payment reply belongs to a different or departed payer",
            ));
        }
        Ok(())
    }

    /// Validate this held request against the compiled `Operation::OfferOptionalPayment`.
    #[allow(dead_code)]
    pub(crate) fn validate_operation(
        &self,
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
        } = path::operation_at(catalog, entry, &self.path)?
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
            && events::journal(state).iter().any(|row| matches!(&row.kind,
                events::EventKind::Scheduler(crate::game::scheduler::SchedulerEvent::EnergyChoicePaid {
                    stack, path, ..
                }) if *stack == entry.id && *path == self.path))
        {
            return Err(invalid_state("Energy choice already paid"));
        }
        self.validate(state, entry, payer, cost)
    }

    /// Build the interactive choice slots for this optional payment offer.
    /// When `self.mandatory` is false, always offers `decline`; when true and
    /// payable, omits `decline`. Offers `pay` (and any object-selection slot)
    /// only when the cost is currently payable by `self.payer`.
    #[allow(dead_code)]
    pub(crate) fn slots(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        payer_ref: &RecipientRef,
        cost: &OptionalPaymentCost,
    ) -> Result<Vec<ChoiceSlot>, Error> {
        self.validate(state, entry, payer_ref, cost)?;
        build_slots(state, catalog, entry, self.payer, cost, self.mandatory)
    }

    /// Quote a partial or complete selection without mutating `state`.
    #[allow(dead_code)]
    pub(crate) fn quote(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        payer_ref: &RecipientRef,
        cost: &OptionalPaymentCost,
        prefix: &Selection,
    ) -> Result<PaymentQuote, Error> {
        self.validate(state, entry, payer_ref, cost)?;
        reject_duplicate_slots(prefix)?;
        let slots = build_slots(state, catalog, entry, self.payer, cost, self.mandatory)?;
        match read_answer(prefix)? {
            Some(Answer::Decline) => {
                if self.mandatory
                    && inspect_cost(state, catalog, entry, self.payer, cost)?.payable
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
                let availability = inspect_cost(state, catalog, entry, self.payer, cost)?;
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

    /// Fail-closed validation and atomic commitment of the player's reply.
    /// Rejects wrong actors, unpayable costs, invalid object sets, and extra
    /// slots alongside `decline` without mutating `state`.
    #[allow(dead_code)]
    pub(crate) fn commit_payment(
        &self,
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
        self.validate(state, entry, payer_ref, cost)?;
        reject_duplicate_slots(selection)?;
        match read_answer(selection)? {
            Some(Answer::Decline) => {
                if self.mandatory
                    && inspect_cost(state, catalog, entry, self.payer, cost)?.payable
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
                let availability = inspect_cost(state, catalog, entry, self.payer, cost)?;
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
                commit_cost(state, catalog, entry, self.payer, cost, chosen)?;
                Ok(OptionalPaymentOutcome::Paid)
            }
            None => Err(invalid_selection(
                "Choose whether to pay the optional cost",
            )),
        }
    }

    /// Resume `Operation::OfferOptionalPayment` after the payer replies.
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
        actor: SeatId,
        selection: &Selection,
    ) -> Result<EffectProgress, Error> {
        let actual = path::operation_at(catalog, entry, &self.path)?;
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
        let outcome = self.commit_payment(state, catalog, entry, payer, cost, actor, selection)?;
        if matches!(outcome, OptionalPaymentOutcome::Paid)
            && let Some((before, amount)) = energy_choice
        {
            if before.checked_sub(u32::from(amount)) != Some(state.player_energy(actor)?) {
                return Err(invalid_state("Energy choice lost its committed payment"));
            }
            let receipt = events::EventKind::Scheduler(crate::game::scheduler::SchedulerEvent::EnergyChoicePaid {
                actor, stack: entry.id, path: self.path.clone(), before, amount,
            });
            match entry.public_announcement {
                Some(id) => events::emit_caused(state, id, receipt),
                None => events::emit(state, receipt),
            }?;
        }
        if outcome == OptionalPaymentOutcome::Paid
            && let Some(reflexive) = actual.paid_creature_power_reflexive()
        {
            let [ChoiceValue::CostObject { object }] =
                choice_values(selection, OPTIONAL_PAYMENT_OBJECTS)
            else { return Err(invalid_state("reflexive sacrifice lacks its selected object")); };
            let receipt = events::departure(state, *object)
                .ok_or_else(|| invalid_state("reflexive sacrifice lost its paid departure"))?;
            let parent = entry.public_announcement.ok_or_else(|| invalid_state("reflexive payment needs its public parent"))?;
            let departure = receipt.event;
            let cause = events::emit_caused(state, parent, events::EventKind::Scheduler(
                crate::game::scheduler::SchedulerEvent::ReflexiveCreatureSacrificed { actor, departure },
            ))?;
            return Ok(completed(super::enqueue_reflexive_after(state, catalog, entry, reflexive, Some(cause))?));
        }
        let selected_body = match outcome {
            OptionalPaymentOutcome::Paid => then_body.as_slice(),
            OptionalPaymentOutcome::Declined => else_body.as_slice(),
        };
        if !selected_body.is_empty() {
            let child = path::enter_branch(actual, &self.path, outcome.branch())?
                .ok_or_else(|| invalid_state("optional payment branch has no executable child"))?;
            return execute_v4_path(state, catalog, entry, child);
        }
        if let Some(next) = path::after_child_commit(catalog, entry, &self.path)? {
            return execute_v4_path(state, catalog, entry, next);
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
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    payer: SeatId,
    cost: &OptionalPaymentCost,
    mandatory: bool,
) -> Result<Vec<ChoiceSlot>, Error> {
    let availability = inspect_cost(state, catalog, entry, payer, cost)?;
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

fn target_energy_amount(state: &State, catalog: &Catalog, entry: &StackEntry) -> Result<Option<u32>, Error> {
    if entry.object.targets.is_empty() {
        return Ok(None);
    }
    let Some(target) = bindings::legal_target_object(state, catalog, entry, 0)? else {
        return Ok(None);
    };
    let facts = layers::current_characteristics(state, catalog, target)?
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
    match events::event_at(state, event).map(|row| &row.kind) {
        Some(events::EventKind::LifeGained { seat, amount, .. }) if *seat == payer && *amount > 0 => Ok(*amount),
        _ => Err(invalid_state("life payment changed its positive gain receipt")),
    }
}

fn inspect_cost(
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
            payable: events::can_pay_life_with_catalog(
                state, catalog, payer, half_life_rounded_up(state, payer)?,
            ).map_err(Error::from)?,
            object_requirement: None,
        }),
        OptionalPaymentCost::PayLifeFromGain => Ok(CostAvailability {
            payable: events::can_pay_life_with_catalog(
                state, catalog, payer, triggering_life_gain(state, entry, payer)?,
            ).map_err(Error::from)?,
            object_requirement: None,
        }),
        OptionalPaymentCost::PayLife { amount } => Ok(CostAvailability {
            payable: events::can_pay_life_with_catalog(state, catalog, payer, u32::from(*amount)).map_err(Error::from)?,
            object_requirement: None,
        }),
        OptionalPaymentCost::PayEnergy { amount } => Ok(CostAvailability {
            payable: state.player_energy(payer).map_err(Error::from)? >= u32::from(*amount),
            object_requirement: None,
        }),
        OptionalPaymentCost::PayEnergyForTargetManaValue => {
            let available = state.player_energy(payer).map_err(Error::from)?;
            Ok(CostAvailability {
                payable: target_energy_amount(state, catalog, entry)?.is_some_and(|amount| amount <= available),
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
                        .get(events::counter_name(*counter))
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
            let candidates = hand_candidates(state, catalog, entry, payer, predicate)?;
            let required = usize::from(*amount);
            Ok(CostAvailability {
                payable: candidates.len() >= required,
                object_requirement: Some((required, candidates)),
            })
        }
        OptionalPaymentCost::Sacrifice { predicate, amount }
        | OptionalPaymentCost::ReturnToOwnerHand { predicate, amount } => {
            let candidates =
                battlefield_candidates(state, catalog, entry, payer, predicate, false)?;
            let required = usize::from(*amount);
            Ok(CostAvailability {
                payable: candidates.len() >= required,
                object_requirement: Some((required, candidates)),
            })
        }
        OptionalPaymentCost::Tap { predicate, amount } => {
            let candidates = battlefield_candidates(state, catalog, entry, payer, predicate, true)?;
            let required = usize::from(*amount);
            Ok(CostAvailability {
                payable: candidates.len() >= required,
                object_requirement: Some((required, candidates)),
            })
        }
        OptionalPaymentCost::ExileFromGraveyard { predicate, amount } => {
            let candidates = graveyard_candidates(state, catalog, entry, payer, predicate)?;
            let required = usize::from(*amount);
            Ok(CostAvailability {
                payable: candidates.len() >= required,
                object_requirement: Some((required, candidates)),
            })
        }
        // Blight N places N -1/-1 counters on one controlled permanent matching `predicate`.
        OptionalPaymentCost::Blight { predicate, .. } => {
            let candidates =
                battlefield_candidates(state, catalog, entry, payer, predicate, false)?;
            Ok(CostAvailability {
                payable: !candidates.is_empty(),
                object_requirement: Some((1, candidates)),
            })
        }
    }
}

fn hand_candidates(
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    payer: SeatId,
    predicate: &ObjectPredicate,
) -> Result<Vec<ObjectRef>, Error> {
    let read = CharacteristicRead::new(state, catalog);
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
        if read
            .current(reference)?
            .as_ref()
            .is_some_and(|facts| crate::game::layers::matches_with_state(state, catalog, card, facts, predicate, context))
        {
            candidates.push(reference);
        }
    }
    candidates.sort();
    Ok(candidates)
}

fn graveyard_candidates(
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    payer: SeatId,
    predicate: &ObjectPredicate,
) -> Result<Vec<ObjectRef>, Error> {
    let read = CharacteristicRead::new(state, catalog);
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
        if read
            .current(reference)?
            .as_ref()
            .is_some_and(|facts| predicate_matches(facts, predicate, context))
        {
            candidates.push(reference);
        }
    }
    candidates.sort();
    Ok(candidates)
}

fn battlefield_candidates(
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    payer: SeatId,
    predicate: &ObjectPredicate,
    require_untapped_face_up: bool,
) -> Result<Vec<ObjectRef>, Error> {
    let read = CharacteristicRead::new(state, catalog);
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
        if read
            .current(reference)?
            .as_ref()
            .is_some_and(|facts| predicate_matches(facts, predicate, context))
        {
            candidates.push(reference);
        }
    }
    candidates.sort();
    Ok(candidates)
}

fn commit_cost(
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
                Some(object) => events::damage_source_for_object(state, catalog, object)
                    .map_err(|error| effect_error(entry, error))?,
                None => None,
            };
            events::pay_life_with_event(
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
            let amount = target_energy_amount(state, catalog, entry)?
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
            let prepared = events::prepare_counter_payment(state, &paid)
                .map_err(|error| effect_error(entry, error))?;
            events::commit_counters_with_catalog(state, catalog, prepared)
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
                state.random_below(Some("discard-random"), hand.len() as u64).map_err(Error::from)? as usize
            };
            commit_zone_cost(state, catalog, entry, payer, vec![hand[index]], Zone::Graveyard,
                PaidDepartureKind::Discard, CostSlotId(0))
        }
        OptionalPaymentCost::Discard { .. } => commit_zone_cost(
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
            let events = events::commit_ordinary_taps(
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
            let prepared = events::prepare_resolved_counters_with_actor(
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
            events::commit_counters_with_catalog(state, catalog, prepared)
                .map_err(|error| effect_error(entry, error))?;
            Ok(())
        }
    }
}

#[allow(clippy::too_many_arguments)]
fn commit_zone_cost(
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
    let arrivals = events::move_zones_for_cost(state, catalog, proposals)
        .map_err(|error| effect_error(entry, error))?;
    if arrivals.len() != expected {
        return Err(invalid_state(
            "optional payment did not commit every chosen zone movement",
        ));
    }
    if operation == PaidDepartureKind::Discard && !arrivals.is_empty() {
        events::publish_effect_discard(state, catalog, payer, payer, &arrivals, cause(entry))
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
    use super::*;
    use crate::game::artifacts::{
        AbilityKind, CardDefinition, CardProvenance, CardType, ManaColor, ManaCost,
        TargetRequirement, TriggerEvent, fixture_ability, fixture_catalog_v6,
    };
    use crate::game::effects::execute_instruction;
    use crate::game::scheduler::{ProgramRef, StackKind, StackObject};
    use crate::game::state::{Fixture, FixtureCard, FixturePlayer, GameConfig, ManaPool};
    use crate::game::wire::{ChoiceInput, Target};

    const CONTROLLER: SeatId = SeatId(0);
    const OPPONENT: SeatId = SeatId(1);
    const SOURCE_ID: &str = "60000000-0000-0000-0000-000000000001";
    const CREATURE_ID: &str = "60000000-0000-0000-0000-000000000002";
    const SPELL_ID: &str = "60000000-0000-0000-0000-000000000003";

    fn fixture_card(
        id: &str,
        name: &str,
        card_types: Vec<CardType>,
        ability: Option<(Vec<TargetRequirement>, Vec<Operation>)>,
    ) -> CardDefinition {
        let pin = "3".repeat(64);
        let is_creature = card_types.contains(&CardType::Creature);
        let is_instant_or_sorcery = card_types.contains(&CardType::Instant)
            || card_types.contains(&CardType::Sorcery);
        let mut abilities = vec![fixture_ability(
            format!("{id}:spell"),
            AbilityKind::Spell,
            Vec::new(),
            if is_instant_or_sorcery {
                vec![Operation::GainLife { amount: 1 }]
            } else {
                Vec::new()
            },
        )];
        if let Some((targets, instructions)) = ability {
            abilities.push(fixture_ability(
                format!("{id}:trigger"),
                AbilityKind::Triggered {
                    event: TriggerEvent::SelfEnteredBattlefield,
                },
                targets,
                instructions,
            ));
        }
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
            colors: vec![ManaColor::White],
            color_identity: vec![ManaColor::White],
            mana_cost: Some(ManaCost {
                generic: 1,
                colored: [1, 0, 0, 0, 0, 0],
            }),
            aura_enchant: None,
            abilities,
            source: CardProvenance {
                oracle_source_hash: pin.clone(),
                rulings_source_hash: pin.clone(),
                card_program_fingerprint: pin,
                commander_legal: true,
            },
                saga_final_chapter: None,
        }
    }

    fn setup_state(
        catalog: &Catalog,
        controller_life: i32,
        opponent_life: i32,
        extra_cards: Vec<FixtureCard>,
    ) -> (State, ObjectRef) {
        let mut cards = vec![FixtureCard {
            definition: SOURCE_ID.into(),
            owner: CONTROLLER,
            controller: CONTROLLER,
            zone: Zone::Battlefield,
            tapped: false,
            commander: false,
        }];
        cards.extend(extra_cards);
        let state = State::from_fixture(
            catalog,
            Fixture {
                game_id: "optional-payment-test".into(),
                seed: 11,
                first_player: CONTROLLER,
                config: GameConfig::default(),
                players: vec![
                    FixturePlayer {
                        label: "Controller".into(),
                        life: controller_life,
                    },
                    FixturePlayer {
                        label: "Opponent".into(),
                        life: opponent_life,
                    },
                ],
                cards,
            },
        )
        .unwrap();
        let source_id = state.objects_in(CONTROLLER, Zone::Battlefield)[0];
        let source_ref = state.card(source_id).unwrap().reference();
        (state, source_ref)
    }

    fn sample_entry(source: ObjectRef, targets: Vec<Target>) -> StackEntry {
        StackEntry {
            id: StackId(4),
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
            reflexive_body: Vec::new(),
            reflexive_paid_x: None,
            object: StackObject {
                controller: CONTROLLER,
                kind: StackKind::TriggeredAbility,
                source: Some(source),
                program: ProgramRef {
                    card: SOURCE_ID.into(),
                    ability: Some(format!("{SOURCE_ID}:trigger")),
                },
                targets,
            },
            instruction: 0,
            targets_checked: true,
        }
    }

    fn answer_selection(answer: &str) -> Selection {
        Selection {
            choices: vec![ChoiceInput {
                slot: OPTIONAL_PAYMENT_ANSWER.into(),
                values: vec![ChoiceValue::Option { id: answer.into() }],
            }],
        }
    }

    fn pay_with_objects(objects: &[ObjectRef]) -> Selection {
        Selection {
            choices: vec![
                ChoiceInput {
                    slot: OPTIONAL_PAYMENT_ANSWER.into(),
                    values: vec![ChoiceValue::Option { id: PAY.into() }],
                },
                ChoiceInput {
                    slot: OPTIONAL_PAYMENT_OBJECTS.into(),
                    values: objects
                        .iter()
                        .copied()
                        .map(|object| ChoiceValue::CostObject { object })
                        .collect(),
                },
            ],
        }
    }

    #[test]
    fn half_current_life_payment_rounds_up_at_commit_and_validates_actor() {
        let cost = OptionalPaymentCost::PayHalfCurrentLifeRoundedUp;
        let payer = RecipientRef::Controller;
        let then_body = vec![Operation::Draw { amount: 1 }];
        let op = Operation::OfferOptionalPayment {
            payer: payer.clone(), cost: cost.clone(),
            then_body: then_body.clone(), else_body: vec![], mandatory: false,
        };
        let catalog = fixture_catalog_v6(vec![fixture_card(
            SOURCE_ID, "Payment source", vec![CardType::Enchantment],
            Some((vec![], vec![op])),
        )]).unwrap();
        for (life, answer, expected) in [(11, PAY, 5), (10, PAY, 5), (11, DECLINE, 11), (1, PAY, 0)] {
            let (mut state, source) = setup_state(&catalog, life, 40, vec![]);
            let entry = sample_entry(source, vec![]);
            let request = OptionalPaymentRequest::prepare(
                &state, &entry, InstructionPath::flat(0).unwrap(), &payer,
                &cost, &then_body, &[], false,
            ).unwrap().unwrap();
            assert!(request.commit_payment(
                &mut state, &catalog, &entry, &payer, &cost, OPPONENT, &answer_selection(PAY),
            ).is_err());
            assert_eq!(state.player(CONTROLLER).unwrap().life, life);
            let outcome = request.commit_payment(
                &mut state, &catalog, &entry, &payer, &cost, CONTROLLER, &answer_selection(answer),
            ).unwrap();
            assert_eq!(outcome == OptionalPaymentOutcome::Paid, answer == PAY);
            assert_eq!(state.player(CONTROLLER).unwrap().life, expected);
        }
    }

    #[test]
    fn accept_and_pay_commits_life_cost_and_executes_then_branch() {
        let payer_ref = RecipientRef::AnnouncedTarget { slot: 0 };
        let cost = OptionalPaymentCost::PayLife { amount: 2 };
        let then_body = vec![Operation::Draw { amount: 1 }];
        let else_body = vec![Operation::GainLife { amount: 3 }];
        let op = Operation::OfferOptionalPayment {
            payer: payer_ref.clone(),
            cost: cost.clone(),
            then_body: then_body.clone(),
            else_body: else_body.clone(),
            mandatory: false,
        };
        let catalog = fixture_catalog_v6(vec![
            fixture_card(
                SOURCE_ID,
                "Tax Source",
                vec![CardType::Enchantment],
                Some((vec![TargetRequirement::Player], vec![op])),
            ),
            fixture_card(SPELL_ID, "Library Card", vec![CardType::Instant], None),
        ])
        .unwrap();
        let (mut state, source) = setup_state(
            &catalog,
            40,
            10,
            vec![FixtureCard {
                definition: SPELL_ID.into(),
                owner: CONTROLLER,
                controller: CONTROLLER,
                zone: Zone::Library,
                tapped: false,
                commander: false,
            }],
        );
        let entry = sample_entry(source, vec![Target::Player { seat: OPPONENT }]);
        let root = InstructionPath::flat(0).unwrap();

        let request = OptionalPaymentRequest::prepare(
            &state,
            &entry,
            root.clone(),
            &payer_ref,
            &cost,
            &then_body,
            &else_body,
            false,
        )
        .unwrap()
        .unwrap();
        assert_eq!(request.actor(), OPPONENT);
        assert_eq!(request.path(), &root);

        let slots = request
            .slots(&state, &catalog, &entry, &payer_ref, &cost)
            .unwrap();
        assert_eq!(slots.len(), 1);
        assert!(slots[0].options.contains(&ChoiceValue::Option {
            id: PAY.into(),
        }));
        assert!(slots[0].options.contains(&ChoiceValue::Option {
            id: DECLINE.into(),
        }));

        let initial_quote = request
            .quote(
                &state,
                &catalog,
                &entry,
                &payer_ref,
                &cost,
                &Selection {
                    choices: Vec::new(),
                },
            )
            .unwrap();
        assert!(!initial_quote.can_finish);
        assert_eq!(initial_quote.next[0].id, OPTIONAL_PAYMENT_ANSWER);

        let pay_quote = request
            .quote(
                &state,
                &catalog,
                &entry,
                &payer_ref,
                &cost,
                &answer_selection(PAY),
            )
            .unwrap();
        assert!(pay_quote.can_finish);

        let outcome = request
            .commit_payment(
                &mut state,
                &catalog,
                &entry,
                &payer_ref,
                &cost,
                OPPONENT,
                &answer_selection(PAY),
            )
            .unwrap();
        assert_eq!(outcome, OptionalPaymentOutcome::Paid);
        assert_eq!(outcome.branch(), InstructionBranch::Then);
        assert_eq!(state.player(OPPONENT).unwrap().life, 8);

        let child = root.child(outcome.branch(), 0).unwrap();
        execute_instruction(&mut state, &catalog, &entry, &then_body[0], &child).unwrap();
        assert_eq!(state.objects_in(CONTROLLER, Zone::Hand).len(), 1);
        assert_eq!(state.player(CONTROLLER).unwrap().life, 40);
    }

    #[test]
    fn decline_skips_payment_and_executes_declined_branch() {
        let payer_ref = RecipientRef::AnnouncedTarget { slot: 0 };
        let cost = OptionalPaymentCost::PayLife { amount: 2 };
        let then_body = vec![Operation::Draw { amount: 1 }];
        let else_body = vec![Operation::GainLife { amount: 3 }];
        let op = Operation::OfferOptionalPayment {
            payer: payer_ref.clone(),
            cost: cost.clone(),
            then_body: then_body.clone(),
            else_body: else_body.clone(),
            mandatory: false,
        };
        let catalog = fixture_catalog_v6(vec![
            fixture_card(
                SOURCE_ID,
                "Tax Source",
                vec![CardType::Enchantment],
                Some((vec![TargetRequirement::Player], vec![op])),
            ),
            fixture_card(SPELL_ID, "Library Card", vec![CardType::Instant], None),
        ])
        .unwrap();
        let (mut state, source) = setup_state(
            &catalog,
            40,
            10,
            vec![FixtureCard {
                definition: SPELL_ID.into(),
                owner: CONTROLLER,
                controller: CONTROLLER,
                zone: Zone::Library,
                tapped: false,
                commander: false,
            }],
        );
        let entry = sample_entry(source, vec![Target::Player { seat: OPPONENT }]);
        let root = InstructionPath::flat(0).unwrap();

        let request = OptionalPaymentRequest::prepare(
            &state,
            &entry,
            root.clone(),
            &payer_ref,
            &cost,
            &then_body,
            &else_body,
            false,
        )
        .unwrap()
        .unwrap();

        // Extra slot alongside decline fails without mutating state.
        let before = serde_json::to_vec(&state).unwrap();
        let bad_decline = Selection {
            choices: vec![
                ChoiceInput {
                    slot: OPTIONAL_PAYMENT_ANSWER.into(),
                    values: vec![ChoiceValue::Option { id: DECLINE.into() }],
                },
                ChoiceInput {
                    slot: OPTIONAL_PAYMENT_OBJECTS.into(),
                    values: Vec::new(),
                },
            ],
        };
        assert_eq!(
            request
                .commit_payment(
                    &mut state,
                    &catalog,
                    &entry,
                    &payer_ref,
                    &cost,
                    OPPONENT,
                    &bad_decline,
                )
                .unwrap_err()
                .code,
            ErrorCode::InvalidSelection
        );
        assert_eq!(serde_json::to_vec(&state).unwrap(), before);

        let outcome = request
            .commit_payment(
                &mut state,
                &catalog,
                &entry,
                &payer_ref,
                &cost,
                OPPONENT,
                &answer_selection(DECLINE),
            )
            .unwrap();
        assert_eq!(outcome, OptionalPaymentOutcome::Declined);
        assert_eq!(outcome.branch(), InstructionBranch::Else);
        assert_eq!(state.player(OPPONENT).unwrap().life, 10);

        let child = root.child(outcome.branch(), 0).unwrap();
        execute_instruction(&mut state, &catalog, &entry, &else_body[0], &child).unwrap();
        assert_eq!(state.player(CONTROLLER).unwrap().life, 43);
        assert_eq!(state.objects_in(CONTROLLER, Zone::Hand).len(), 0);
    }

    #[test]
    fn insufficient_mana_and_life_reject_pay_without_mutating() {
        // Part 1: Insufficient life for `OfferOptionalPayment { PayLife }`.
        let payer_ref = RecipientRef::AnnouncedTarget { slot: 0 };
        let life_cost = OptionalPaymentCost::PayLife { amount: 2 };
        let then_body = vec![Operation::Draw { amount: 1 }];
        let life_op = Operation::OfferOptionalPayment {
            payer: payer_ref.clone(),
            cost: life_cost.clone(),
            then_body: then_body.clone(),
            else_body: Vec::new(),
            mandatory: false,
        };
        let life_catalog = fixture_catalog_v6(vec![fixture_card(
            SOURCE_ID,
            "Life Tax",
            vec![CardType::Enchantment],
            Some((vec![TargetRequirement::Player], vec![life_op])),
        )])
        .unwrap();
        let (mut life_state, life_source) = setup_state(&life_catalog, 40, 1, Vec::new());
        let life_entry = sample_entry(life_source, vec![Target::Player { seat: OPPONENT }]);
        let root = InstructionPath::flat(0).unwrap();
        let life_req = OptionalPaymentRequest::prepare(
            &life_state,
            &life_entry,
            root.clone(),
            &payer_ref,
            &life_cost,
            &then_body,
            &[],
            false,
        )
        .unwrap()
        .unwrap();

        let life_slots = life_req
            .slots(&life_state, &life_catalog, &life_entry, &payer_ref, &life_cost)
            .unwrap();
        assert_eq!(
            life_slots[0].options,
            vec![ChoiceValue::Option { id: DECLINE.into() }]
        );
        let before_life = serde_json::to_vec(&life_state).unwrap();
        assert_eq!(
            life_req
                .commit_payment(
                    &mut life_state,
                    &life_catalog,
                    &life_entry,
                    &payer_ref,
                    &life_cost,
                    OPPONENT,
                    &answer_selection(PAY),
                )
                .unwrap_err()
                .code,
            ErrorCode::InvalidSelection
        );
        assert_eq!(serde_json::to_vec(&life_state).unwrap(), before_life);

        // Part 2: Insufficient mana for Smothering Tithe-style mana tax
        // (`OfferOptionalManaPayment` via `optional::OptionalManaRequest`).
        let price = ManaCost {
            generic: 2,
            colored: [0; 6],
        };
        let mana_op = Operation::OfferOptionalManaPayment {
            payer: payer_ref.clone(),
            price,
            then_body: then_body.clone(),
            else_body: Vec::new(),
        };
        let mana_catalog = fixture_catalog_v6(vec![fixture_card(
            SOURCE_ID,
            "Mana Tax",
            vec![CardType::Enchantment],
            Some((vec![TargetRequirement::Player], vec![mana_op])),
        )])
        .unwrap();
        let (mut mana_state, mana_source) = setup_state(&mana_catalog, 40, 40, Vec::new());
        let mana_entry = sample_entry(mana_source, vec![Target::Player { seat: OPPONENT }]);
        mana_state.scheduler.stack.push(mana_entry.clone());
        let one_colorless: ManaPool = [0, 0, 0, 0, 0, 1];
        mana_state.set_mana(OPPONENT, one_colorless).unwrap();

        let mana_req = optional::OptionalManaRequest::prepare(
            &mana_state,
            &mana_entry,
            root,
            &payer_ref,
            &price,
            &then_body,
            &[],
        )
        .unwrap()
        .unwrap();
        let mana_slots = mana_req
            .slots(&mana_state, &mana_catalog, &mana_entry, &payer_ref, &price)
            .unwrap();
        assert_eq!(mana_slots.len(), 1);
        assert_eq!(
            mana_slots[0].options,
            vec![ChoiceValue::Option { id: DECLINE.into() }]
        );

        let before_mana = serde_json::to_vec(&mana_state).unwrap();
        let pay_mana = Selection {
            choices: vec![ChoiceInput {
                slot: "resolution_payment".into(),
                values: vec![ChoiceValue::Option { id: PAY.into() }],
            }],
        };
        assert_eq!(
            mana_req
                .commit_payment(
                    &mut mana_state,
                    &mana_catalog,
                    &mana_entry,
                    &payer_ref,
                    &price,
                    &pay_mana,
                )
                .unwrap_err()
                .code,
            ErrorCode::IllegalAction
        );
        assert_eq!(serde_json::to_vec(&mana_state).unwrap(), before_mana);
    }

    #[test]
    fn targeted_life_offer_replays_declined_private_hand_only_for_the_payer() {
        let payer = RecipientRef::AnnouncedTarget { slot: 0 };
        let cost = OptionalPaymentCost::PayLife { amount: 7 };
        let else_body = vec![Operation::DiscardHands { players: payer.clone(), random_count: None }];
        let catalog = fixture_catalog_v6(vec![
            fixture_card(SOURCE_ID, "Tax Source", vec![CardType::Enchantment],
                Some((vec![TargetRequirement::Player], vec![Operation::OfferOptionalPayment {
                    payer: payer.clone(), cost: cost.clone(), mandatory: false,
                    then_body: Vec::new(), else_body: else_body.clone(),
                }]))),
            fixture_card(CREATURE_ID, "Hand Card", vec![CardType::Creature], None),
        ]).unwrap();
        let cards = [CONTROLLER, OPPONENT].map(|seat| FixtureCard {
            definition: CREATURE_ID.into(), owner: seat, controller: seat,
            zone: Zone::Hand, tapped: false, commander: false,
        });
        let (mut state, source) = setup_state(&catalog, 40, 40, cards.into());
        let entry = sample_entry(source, vec![Target::Player { seat: OPPONENT }]);
        state.scheduler.stack.push(entry.clone());
        let request = OptionalPaymentRequest::prepare(&state, &entry, InstructionPath::flat(0).unwrap(),
            &payer, &cost, &[], &else_body, false).unwrap().unwrap();
        let before = serde_json::to_vec(&state).unwrap();
        assert!(request.clone().resume(&mut state, &catalog, &entry, CONTROLLER,
            &answer_selection(DECLINE)).is_err());
        assert_eq!(serde_json::to_vec(&state).unwrap(), before);

        let restored_request: OptionalPaymentRequest =
            serde_json::from_slice(&serde_json::to_vec(&request).unwrap()).unwrap();
        let mut replay = state.clone();
        request.resume(&mut state, &catalog, &entry, OPPONENT, &answer_selection(DECLINE)).unwrap();
        restored_request.resume(&mut replay, &catalog, &entry, OPPONENT,
            &answer_selection(DECLINE)).unwrap();
        assert_eq!(serde_json::to_vec(&state).unwrap(), serde_json::to_vec(&replay).unwrap());
        assert_eq!(state.objects_in(CONTROLLER, Zone::Hand).len(), 1);
        assert!(state.objects_in(OPPONENT, Zone::Hand).is_empty());
        assert_eq!(state.objects_in(OPPONENT, Zone::Graveyard).len(), 1);
        assert_eq!(state.player(OPPONENT).unwrap().life, 40);
    }

    #[test]
    fn wrong_actor_rejected_without_mutating() {
        let payer_ref = RecipientRef::AnnouncedTarget { slot: 0 };
        let cost = OptionalPaymentCost::PayLife { amount: 2 };
        let then_body = vec![Operation::Draw { amount: 1 }];
        let op = Operation::OfferOptionalPayment {
            payer: payer_ref.clone(),
            cost: cost.clone(),
            then_body: then_body.clone(),
            else_body: Vec::new(),
            mandatory: false,
        };
        let catalog = fixture_catalog_v6(vec![fixture_card(
            SOURCE_ID,
            "Tax Source",
            vec![CardType::Enchantment],
            Some((vec![TargetRequirement::Player], vec![op])),
        )])
        .unwrap();
        let (mut state, source) = setup_state(&catalog, 40, 40, Vec::new());
        let entry = sample_entry(source, vec![Target::Player { seat: OPPONENT }]);
        let root = InstructionPath::flat(0).unwrap();

        let request = OptionalPaymentRequest::prepare(
            &state,
            &entry,
            root,
            &payer_ref,
            &cost,
            &then_body,
            &[],
            false,
        )
        .unwrap()
        .unwrap();

        let before = serde_json::to_vec(&state).unwrap();
        assert_eq!(
            request
                .commit_payment(
                    &mut state,
                    &catalog,
                    &entry,
                    &payer_ref,
                    &cost,
                    CONTROLLER,
                    &answer_selection(PAY),
                )
                .unwrap_err()
                .code,
            ErrorCode::InvalidState
        );
        assert_eq!(serde_json::to_vec(&state).unwrap(), before);
        assert_eq!(state.player(OPPONENT).unwrap().life, 40);

        // Request serialized roundtrip preserves exact identity.
        let encoded = serde_json::to_value(&request).unwrap();
        assert_eq!(
            serde_json::from_value::<OptionalPaymentRequest>(encoded).unwrap(),
            request
        );
    }

    #[test]
    fn object_and_source_costs_commit_and_reject_invalid_selections() {
        let payer_ref = RecipientRef::Controller;
        let then_body = vec![Operation::Draw { amount: 1 }];
        let catalog = fixture_catalog_v6(vec![
            fixture_card(
                SOURCE_ID,
                "Source Permanent",
                vec![CardType::Artifact],
                Some((
                    Vec::new(),
                    vec![Operation::OfferOptionalPayment {
                        payer: payer_ref.clone(),
                        cost: OptionalPaymentCost::SacrificeSource,
                        then_body: then_body.clone(),
                        else_body: Vec::new(),
                        mandatory: false,
                    }],
                )),
            ),
            fixture_card(CREATURE_ID, "Bear", vec![CardType::Creature], None),
            fixture_card(SPELL_ID, "Spell", vec![CardType::Instant], None),
        ])
        .unwrap();
        let (mut state, source) = setup_state(
            &catalog,
            40,
            40,
            vec![
                FixtureCard {
                    definition: CREATURE_ID.into(),
                    owner: CONTROLLER,
                    controller: CONTROLLER,
                    zone: Zone::Battlefield,
                    tapped: false,
                    commander: false,
                },
                FixtureCard {
                    definition: SPELL_ID.into(),
                    owner: CONTROLLER,
                    controller: CONTROLLER,
                    zone: Zone::Hand,
                    tapped: false,
                    commander: false,
                },
                FixtureCard {
                    definition: SPELL_ID.into(),
                    owner: CONTROLLER,
                    controller: CONTROLLER,
                    zone: Zone::Graveyard,
                    tapped: false,
                    commander: false,
                },
            ],
        );
        let entry = sample_entry(source, Vec::new());
        let root = InstructionPath::flat(0).unwrap();
        let bear_id = state
            .objects_in(CONTROLLER, Zone::Battlefield)
            .iter()
            .copied()
            .find(|&id| id != source.id)
            .unwrap();
        let bear = state.card(bear_id).unwrap().reference();
        let hand_card = state
            .card(state.objects_in(CONTROLLER, Zone::Hand)[0])
            .unwrap()
            .reference();
        let gy_card = state
            .card(state.objects_in(CONTROLLER, Zone::Graveyard)[0])
            .unwrap()
            .reference();

        // Tap cost rejects ineligible object without mutating.
        let tap_cost = OptionalPaymentCost::Tap {
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                types_any: vec![CardType::Creature],
                ..ObjectPredicate::default()
            },
            amount: 1,
        };
        let req = OptionalPaymentRequest::prepare(
            &state,
            &entry,
            root.clone(),
            &payer_ref,
            &tap_cost,
            &then_body,
            &[],
            false,
        )
        .unwrap()
        .unwrap();
        let before = serde_json::to_vec(&state).unwrap();
        assert_eq!(
            req.commit_payment(
                &mut state,
                &catalog,
                &entry,
                &payer_ref,
                &tap_cost,
                CONTROLLER,
                &pay_with_objects(&[source]),
            )
            .unwrap_err()
            .code,
            ErrorCode::InvalidSelection
        );
        assert_eq!(serde_json::to_vec(&state).unwrap(), before);
        req.commit_payment(
            &mut state,
            &catalog,
            &entry,
            &payer_ref,
            &tap_cost,
            CONTROLLER,
            &pay_with_objects(&[bear]),
        )
        .unwrap();
        assert!(state.object(bear).unwrap().tapped);

        // Blight puts N -1/-1 counters on one chosen creature.
        let blight_cost = OptionalPaymentCost::Blight {
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                types_any: vec![CardType::Creature],
                ..ObjectPredicate::default()
            },
            amount: 2,
        };
        req.commit_payment(
            &mut state,
            &catalog,
            &entry,
            &payer_ref,
            &blight_cost,
            CONTROLLER,
            &pay_with_objects(&[bear]),
        )
        .unwrap();
        assert_eq!(state.object(bear).unwrap().counters.get("-1/-1"), Some(&2));

        // Discard moves chosen hand card to graveyard.
        let discard_cost = OptionalPaymentCost::Discard {
            predicate: ObjectPredicate {
                zones: vec![Zone::Hand],
                ..ObjectPredicate::default()
            },
            amount: 1,
        };
        req.commit_payment(
            &mut state,
            &catalog,
            &entry,
            &payer_ref,
            &discard_cost,
            CONTROLLER,
            &pay_with_objects(&[hand_card]),
        )
        .unwrap();
        assert_eq!(state.objects_in(CONTROLLER, Zone::Hand).len(), 0);

        // ExileFromGraveyard moves chosen graveyard card to exile.
        let exile_gy_cost = OptionalPaymentCost::ExileFromGraveyard {
            predicate: ObjectPredicate {
                zones: vec![Zone::Graveyard],
                ..ObjectPredicate::default()
            },
            amount: 1,
        };
        req.commit_payment(
            &mut state,
            &catalog,
            &entry,
            &payer_ref,
            &exile_gy_cost,
            CONTROLLER,
            &pay_with_objects(&[gy_card]),
        )
        .unwrap();
        assert_eq!(state.objects_in(CONTROLLER, Zone::Exile).len(), 1);

        // ReturnToOwnerHand bounces the chosen permanent.
        let bounce_cost = OptionalPaymentCost::ReturnToOwnerHand {
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                types_any: vec![CardType::Creature],
                ..ObjectPredicate::default()
            },
            amount: 1,
        };
        req.commit_payment(
            &mut state,
            &catalog,
            &entry,
            &payer_ref,
            &bounce_cost,
            CONTROLLER,
            &pay_with_objects(&[bear]),
        )
        .unwrap();
        assert_eq!(state.objects_in(CONTROLLER, Zone::Hand).len(), 1);

        // Sacrifice moves a chosen controlled permanent to graveyard.
        let bear_in_hand = state
            .card(state.objects_in(CONTROLLER, Zone::Hand)[0])
            .unwrap()
            .reference();
        let bear_replayed = state
            .move_object(bear_in_hand, Zone::Battlefield, Some(CONTROLLER))
            .unwrap();
        let sacrifice_cost = OptionalPaymentCost::Sacrifice {
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                types_any: vec![CardType::Creature],
                ..ObjectPredicate::default()
            },
            amount: 1,
        };
        req.commit_payment(
            &mut state,
            &catalog,
            &entry,
            &payer_ref,
            &sacrifice_cost,
            CONTROLLER,
            &pay_with_objects(&[bear_replayed]),
        )
        .unwrap();
        assert!(state.object(bear_replayed).is_err());

        // RemoveSourceCounter removes counters from the source.
        state.add_counters(source, "charge", 2).unwrap();
        let remove_cost = OptionalPaymentCost::RemoveSourceCounter {
            counter: CounterKind::Charge,
            amount: 1,
        };
        req.commit_payment(
            &mut state,
            &catalog,
            &entry,
            &payer_ref,
            &remove_cost,
            CONTROLLER,
            &answer_selection(PAY),
        )
        .unwrap();
        assert_eq!(state.object(source).unwrap().counters.get("charge"), Some(&1));

        // SacrificeSource moves the source permanent to graveyard.
        req.commit_payment(
            &mut state,
            &catalog,
            &entry,
            &payer_ref,
            &OptionalPaymentCost::SacrificeSource,
            CONTROLLER,
            &answer_selection(PAY),
        )
        .unwrap();
        assert!(state.object(source).is_err());
    }

    #[test]
    fn opponent_entry_cost_collects_in_apnap_order_before_simultaneous_sacrifice() {
        use crate::game::artifacts::private_selection::{ApnapAction,ApnapSelection,ApnapZone};
        use crate::game::effects::private_selection::{ApnapChoice,ApnapStep};
        use crate::game::scheduler::NativeDecisionReceipt;
        let c=SeatId(2);
        let spec=ApnapSelection {
            players:RecipientRef::Opponents,zone:ApnapZone::Battlefield,
            predicate:ObjectPredicate { zones:vec![Zone::Battlefield], ..Default::default() },
            count:1, minimum:None, count_expr:None, alternative_discard:None,hidden:false,
            action:ApnapAction::SacrificeUnlessPay {generic:2},
        };
        let catalog=fixture_catalog_v6(vec![
            fixture_card(SOURCE_ID,"Tax",vec![CardType::Creature],Some((vec![],vec![
                Operation::ChooseCardsApnap {selection:spec}
            ]))),
            fixture_card(CREATURE_ID,"Subject",vec![CardType::Creature],None),
        ]).unwrap();
        let mut state=State::from_fixture(&catalog,Fixture {
            game_id:"opponent-payment".into(),seed:77,first_player:CONTROLLER,
            config:GameConfig::default(),
            players:["A","B","C"].into_iter().map(|label| FixturePlayer {label:label.into(),life:40}).collect(),
            cards:[(CONTROLLER,SOURCE_ID),(OPPONENT,CREATURE_ID),(c,CREATURE_ID)]
                .into_iter().map(|(owner,id)| FixtureCard {
                    definition:id.into(),owner,controller:owner,zone:Zone::Battlefield,tapped:false,commander:false
                }).collect(),
        }).unwrap();
        let source=state.card(state.objects_in(CONTROLLER,Zone::Battlefield)[0]).unwrap().reference();
        let entry=sample_entry(source,vec![]);
        state.scheduler.stack.push(entry.clone());
        let mut step=ApnapChoice::begin(&state,&catalog,&entry,InstructionPath::flat(0).unwrap()).unwrap();
        for actor in [OPPONENT,c] {
            for payment in [true,false] {
                let ApnapStep::AwaitingSeat(request)=step else {panic!("lost APNAP choice")};
                assert_eq!(request.actor(),actor);
                assert_eq!(request.mana_request().is_some(),payment);
                let slots=request.slots(&state,&catalog,&entry).unwrap();
                assert_eq!(slots[0].options.len(),1);
                let selection=Selection {choices:vec![ChoiceInput {
                    slot:slots[0].id.clone(),values:slots[0].options.clone()
                }]};
                let grant:NativeDecisionReceipt=serde_json::from_value(serde_json::json!({
                    "actor":actor,"decision":1,"revision":0,"approved_optional":false,"event":null
                })).unwrap();
                let restored:ApnapChoice=serde_json::from_slice(&serde_json::to_vec(&request).unwrap()).unwrap();
                step=restored.commit_reply(&mut state,&catalog,&entry,&selection,grant).unwrap();
                if actor == OPPONENT || payment { assert_eq!(state.battlefield().count(),3); }
            }
        }
        assert!(matches!(step,ApnapStep::Complete(true)));
        assert_eq!(state.battlefield().count(),1);
        assert!(state.object(source).is_ok());
        assert_eq!(events::journal(&state).iter().filter(|row| matches!(&row.kind,
            events::EventKind::ZoneChanged {details:Some(details),..} if details.sacrificed)).count(),2);
    }

    #[test]
    fn opponent_sacrifice_payment_checks_seat_price_and_resume_without_double_payment() {
        use crate::game::artifacts::private_selection::{ApnapAction,ApnapSelection,ApnapZone};
        use crate::game::effects::private_selection::{ApnapChoice,ApnapStep};
        use crate::game::scheduler::NativeDecisionReceipt;
        use crate::game::wire::ChoiceValue;
        let spec = ApnapSelection {
            players:RecipientRef::Opponents,zone:ApnapZone::Battlefield,
            predicate:ObjectPredicate { zones:vec![Zone::Battlefield], ..Default::default() },
            count:1, minimum:None, count_expr:None, alternative_discard:None, hidden:false,
            action:ApnapAction::SacrificeUnlessPay {generic:1},
        };
        spec.validate().unwrap();
        let mut bad = spec.clone();
        bad.players = RecipientRef::AllPlayers;
        assert!(bad.validate().is_err());
        bad = spec.clone();
        bad.action = ApnapAction::SacrificeUnlessPay {generic:0};
        assert!(bad.validate().is_err());
        let catalog = fixture_catalog_v6(vec![
            fixture_card(SOURCE_ID,"Tax",vec![CardType::Creature],Some((vec![],vec![
                Operation::ChooseCardsApnap {selection:spec}
            ]))),
            fixture_card(CREATURE_ID,"Sacrifice",vec![CardType::Creature],None),
        ]).unwrap();
        let (mut state,source) = setup_state(&catalog,40,40,vec![FixtureCard {
            definition:CREATURE_ID.into(), owner:OPPONENT,controller:OPPONENT,
            zone:Zone::Battlefield,tapped:false,commander:false,
        }]);
        state.set_mana(OPPONENT,[0,0,0,0,0,1]).unwrap();
        let entry = sample_entry(source,vec![]);
        state.scheduler.stack.push(entry.clone());
        let ApnapStep::AwaitingSeat(request) = ApnapChoice::begin(&state,&catalog,&entry,
            InstructionPath::flat(0).unwrap()).unwrap() else {panic!("missing payment")};
        assert_eq!(request.actor(),OPPONENT);
        let slots = request.slots(&state,&catalog,&entry).unwrap();
        assert_eq!(slots[0].id,"resolution_payment");
        let answer = |id:&str| Selection { choices:vec![ChoiceInput {
            slot:slots[0].id.clone(),values:vec![ChoiceValue::Option {id:id.into()}]
        }]};
        let receipt = |actor:SeatId| -> NativeDecisionReceipt {
            serde_json::from_value(serde_json::json!({
                "actor":actor,"decision":1,"revision":0,"approved_optional":false,"event":null
            })).unwrap()
        };
        let before = state.clone();
        assert!(request.clone().commit_reply(&mut state,&catalog,&entry,
            &answer("pay"),receipt(CONTROLLER)).is_err());
        assert_eq!(state,before);
        let mut paid = state.clone();
        assert!(matches!(request.clone().commit_reply(&mut paid,&catalog,&entry,
            &answer("pay"),receipt(OPPONENT)).unwrap(),ApnapStep::Complete(true)));
        assert_eq!(paid.player(OPPONENT).unwrap().mana,[0;6]);
        assert_eq!(paid.battlefield().count(),2);
        let ApnapStep::AwaitingSeat(choice) = request.commit_reply(&mut state,&catalog,&entry,
            &answer("decline"),receipt(OPPONENT)).unwrap() else {panic!("missing sacrifice")};
        assert!(choice.mana_request().is_none());
        let restored: ApnapChoice = serde_json::from_slice(&serde_json::to_vec(&choice).unwrap()).unwrap();
        let options = restored.slots(&state,&catalog,&entry).unwrap();
        assert_eq!(options[0].options.len(),1);
        let pick = Selection { choices:vec![ChoiceInput {
            slot:options[0].id.clone(), values:options[0].options.clone(),
        }]};
        assert!(matches!(restored.commit_reply(&mut state,&catalog,&entry,&pick,
            receipt(OPPONENT)).unwrap(),ApnapStep::Complete(true)));
        assert_eq!(state.battlefield().count(),1);
        assert_eq!(state.player(OPPONENT).unwrap().mana,[0,0,0,0,0,1]);
        assert!(state.object(source).is_ok());
        assert!(events::journal(&state).iter().any(|event| matches!(&event.kind,
            events::EventKind::ZoneChanged {details:Some(details),..} if details.sacrificed)));
    }

    #[test]
    fn entry_random_discard_offers_only_an_answer_and_replays_the_paid_card() {
        let cost = OptionalPaymentCost::DiscardOneAtRandom;
        let payer = RecipientRef::Controller;
        let decline = vec![Operation::SacrificeSource];
        let op = Operation::OfferOptionalPayment {
            payer:payer.clone(), cost:cost.clone(), then_body:vec![], else_body:decline.clone(),
            mandatory:false,
        };
        assert!(Operation::OfferOptionalPayment {
            payer:RecipientRef::Opponents, cost:cost.clone(), then_body:vec![],
            else_body:decline.clone(), mandatory:false,
        }.validate().is_err());
        let catalog = fixture_catalog_v6(vec![
            fixture_card(SOURCE_ID, "Entry", vec![CardType::Creature], Some((vec![],vec![op]))),
            fixture_card(SPELL_ID, "Fodder", vec![CardType::Instant], None),
        ]).unwrap();
        let held = |count| {
            let cards = (0..count).map(|_| FixtureCard {
                definition:SPELL_ID.into(), owner:CONTROLLER, controller:CONTROLLER,
                zone:Zone::Hand, tapped:false, commander:false,
            }).collect();
            let (mut state,source) = setup_state(&catalog,40,40,cards);
            let entry = sample_entry(source,vec![]);
            state.scheduler.stack.push(entry.clone());
            let request = OptionalPaymentRequest::prepare(&state,&entry,
                InstructionPath::flat(0).unwrap(),&payer,&cost,&[],&decline,false).unwrap().unwrap();
            (state,entry,request,source)
        };
        let (mut state,entry,request,source) = held(3);
        let before = state.clone();
        let slots = request.slots(&state,&catalog,&entry,&payer,&cost).unwrap();
        assert_eq!(slots.len(),1);
        assert_eq!(slots[0].options.len(),2);
        let hand = state.hand_objects(CONTROLLER).unwrap();
        assert!(request.clone().resume(&mut state,&catalog,&entry,CONTROLLER,
            &pay_with_objects(&hand[..1])).is_err());
        assert!(request.clone().resume(&mut state,&catalog,&entry,OPPONENT,
            &answer_selection(PAY)).is_err());
        assert_eq!(state,before);
        let mut replay: State = serde_json::from_slice(&serde_json::to_vec(&state).unwrap()).unwrap();
        let saved: OptionalPaymentRequest = serde_json::from_slice(&serde_json::to_vec(&request).unwrap()).unwrap();
        request.resume(&mut state,&catalog,&entry,CONTROLLER,&answer_selection(PAY)).unwrap();
        saved.resume(&mut replay,&catalog,&entry,CONTROLLER,&answer_selection(PAY)).unwrap();
        assert_eq!(state,replay);
        assert_eq!(state.objects_in(CONTROLLER,Zone::Hand).len(),2);
        assert!(state.object(source).is_ok());
        assert!(state.rng_position(Some("discard-random")) > before.rng_position(Some("discard-random")));
        let (mut empty,entry,request,source) = held(0);
        let before = empty.clone();
        assert!(request.clone().resume(&mut empty,&catalog,&entry,CONTROLLER,&answer_selection(PAY)).is_err());
        assert_eq!(empty,before);
        request.resume(&mut empty,&catalog,&entry,CONTROLLER,&answer_selection(DECLINE)).unwrap();
        assert!(empty.object(source).is_err());
        assert_eq!(empty.rng_position(Some("discard-random")),before.rng_position(Some("discard-random")));
        assert!(events::journal(&empty).iter().any(|event| matches!(&event.kind,
            events::EventKind::ZoneChanged {from:Some(previous),details:Some(details),..}
                if *previous == source && details.sacrificed)));
    }

    #[test]
    fn empty_then_pays_declines_and_rejects_both_empty() {
        use crate::game::effects::{EffectProgress, InstructionOutcome};

        let payer_ref = RecipientRef::Controller;
        let cost = OptionalPaymentCost::PayLife { amount: 2 };
        let else_body = vec![Operation::SacrificeSource];
        let op = Operation::OfferOptionalPayment {
            payer: payer_ref.clone(),
            cost: cost.clone(),
            then_body: Vec::new(),
            else_body: else_body.clone(),
            mandatory: false,
        };
        let catalog = fixture_catalog_v6(vec![fixture_card(
            SOURCE_ID,
            "Life Maintenance",
            vec![CardType::Enchantment],
            Some((Vec::new(), vec![op])),
        )])
        .unwrap();
        let root = InstructionPath::flat(0).unwrap();

        // Both empty branches must remain strictly rejected.
        let (state_both_empty, source_both_empty) = setup_state(&catalog, 40, 40, Vec::new());
        let entry_both_empty = sample_entry(source_both_empty, Vec::new());
        assert_eq!(
            OptionalPaymentRequest::prepare(
                &state_both_empty,
                &entry_both_empty,
                root.clone(),
                &payer_ref,
                &cost,
                &[],
                &[],
                false,
            )
            .unwrap_err()
            .code,
            ErrorCode::InvalidArtifact
        );

        // Paying with empty then_body commits cost, keeps source, and completes Applied.
        let (mut paid_state, paid_source) = setup_state(&catalog, 40, 40, Vec::new());
        let paid_entry = sample_entry(paid_source, Vec::new());
        paid_state.scheduler.stack.push(paid_entry.clone());
        let paid_req = OptionalPaymentRequest::prepare(
            &paid_state,
            &paid_entry,
            root.clone(),
            &payer_ref,
            &cost,
            &[],
            &else_body,
            false,
        )
        .unwrap()
        .unwrap();
        paid_req
            .validate_operation(&paid_state, &catalog, &paid_entry)
            .unwrap();
        let encoded = serde_json::to_value(&paid_req).unwrap();
        assert_eq!(
            serde_json::from_value::<OptionalPaymentRequest>(encoded).unwrap(),
            paid_req
        );
        let paid_progress = paid_req
            .resume(
                &mut paid_state,
                &catalog,
                &paid_entry,
                CONTROLLER,
                &answer_selection(PAY),
            )
            .unwrap();
        assert!(matches!(
            paid_progress,
            EffectProgress::Complete(InstructionOutcome::Applied)
        ));
        assert_eq!(paid_state.player(CONTROLLER).unwrap().life, 38);
        assert!(paid_state.object(paid_source).is_ok());

        // Declining with empty then_body keeps life unchanged and executes else_body.
        let (mut declined_state, declined_source) = setup_state(&catalog, 40, 40, Vec::new());
        let declined_entry = sample_entry(declined_source, Vec::new());
        declined_state.scheduler.stack.push(declined_entry.clone());
        let declined_req = OptionalPaymentRequest::prepare(
            &declined_state,
            &declined_entry,
            root,
            &payer_ref,
            &cost,
            &[],
            &else_body,
            false,
        )
        .unwrap()
        .unwrap();
        declined_req
            .validate_operation(&declined_state, &catalog, &declined_entry)
            .unwrap();
        let declined_progress = declined_req
            .resume(
                &mut declined_state,
                &catalog,
                &declined_entry,
                CONTROLLER,
                &answer_selection(DECLINE),
            )
            .unwrap();
        assert!(matches!(
            declined_progress,
            EffectProgress::Complete(InstructionOutcome::Applied)
        ));
        assert_eq!(declined_state.player(CONTROLLER).unwrap().life, 40);
        assert!(declined_state.object(declined_source).is_err());
    }

    #[test]
    fn source_tap_maintenance_keeps_source_incarnation_across_reply() {
        let payer = RecipientRef::Controller;
        let cost = OptionalPaymentCost::PayLife { amount: 2 };
        let else_body = vec![Operation::SetPublicTapState {
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                is_source: true,
                ..ObjectPredicate::default()
            },
            tapped: true,
            exclude_source: false,
            target_player: None,
        }];
        let op = Operation::OfferOptionalPayment {
            payer: payer.clone(),
            cost: cost.clone(),
            then_body: Vec::new(),
            else_body: else_body.clone(),
            mandatory: false,
        };
        let catalog = fixture_catalog_v6(vec![fixture_card(
            SOURCE_ID, "Life Maintenance", vec![CardType::Creature],
            Some((Vec::new(), vec![op])),
        )]).unwrap();
        for (answer, life, tapped) in [(PAY, 38, false), (DECLINE, 40, true)] {
            let other = FixtureCard {
                definition: SOURCE_ID.into(),
                owner: OPPONENT,
                controller: OPPONENT,
                zone: Zone::Battlefield,
                tapped: false,
                commander: false,
            };
            let (mut state, source) = setup_state(&catalog, 40, 40, vec![other]);
            let entry = sample_entry(source, Vec::new());
            state.scheduler.stack.push(entry.clone());
            let request = OptionalPaymentRequest::prepare(
                &state, &entry, InstructionPath::flat(0).unwrap(),
                &payer, &cost, &[], &else_body, false,
            ).unwrap().unwrap();
            let request: OptionalPaymentRequest = serde_json::from_slice(
                &serde_json::to_vec(&request).unwrap()
            ).unwrap();
            let before = state.clone();
            assert!(request.clone().resume(&mut state, &catalog, &entry, OPPONENT, &answer_selection(answer)).is_err());
            assert_eq!(state, before);
            request.resume(&mut state, &catalog, &entry, CONTROLLER, &answer_selection(answer)).unwrap();
            assert_eq!(state.player(CONTROLLER).unwrap().life, life);
            assert_eq!(state.object(source).unwrap().tapped, tapped);
            let other = state.objects_in(OPPONENT, Zone::Battlefield)[0];
            assert!(!state.card(other).unwrap().tapped);
        }
    }

    #[test]
    fn mandatory_payment_forbids_decline_when_payable_and_resolves_when_unpayable() {
        use crate::game::effects::{EffectProgress, InstructionOutcome};

        let payer_ref = RecipientRef::Controller;
        let cost = OptionalPaymentCost::PayLife { amount: 2 };
        let then_body = vec![Operation::GainLife { amount: 1 }];
        let op = Operation::OfferOptionalPayment {
            payer: payer_ref.clone(),
            cost: cost.clone(),
            then_body: then_body.clone(),
            else_body: Vec::new(),
            mandatory: true,
        };
        let catalog = fixture_catalog_v6(vec![fixture_card(
            SOURCE_ID,
            "Mandatory Life Cost",
            vec![CardType::Enchantment],
            Some((Vec::new(), vec![op])),
        )])
        .unwrap();
        let root = InstructionPath::flat(0).unwrap();

        // Payable mandatory payment omits DECLINE and rejects crafted DECLINE replies.
        let (mut state, source) = setup_state(&catalog, 40, 40, Vec::new());
        let entry = sample_entry(source, Vec::new());
        state.scheduler.stack.push(entry.clone());
        let req = OptionalPaymentRequest::prepare(
            &state,
            &entry,
            root.clone(),
            &payer_ref,
            &cost,
            &then_body,
            &[],
            true,
        )
        .unwrap()
        .unwrap();
        assert!(req.is_mandatory());
        let slots = req.slots(&state, &catalog, &entry, &payer_ref, &cost).unwrap();
        assert_eq!(slots[0].options, vec![ChoiceValue::Option { id: PAY.into() }]);
        assert_eq!(
            req.quote(
                &state,
                &catalog,
                &entry,
                &payer_ref,
                &cost,
                &answer_selection(DECLINE),
            )
            .unwrap_err()
            .code,
            ErrorCode::InvalidSelection
        );
        let before = serde_json::to_vec(&state).unwrap();
        assert_eq!(
            req.commit_payment(
                &mut state,
                &catalog,
                &entry,
                &payer_ref,
                &cost,
                CONTROLLER,
                &answer_selection(DECLINE),
            )
            .unwrap_err()
            .code,
            ErrorCode::InvalidSelection
        );
        assert_eq!(serde_json::to_vec(&state).unwrap(), before);
        assert_eq!(
            req.commit_payment(
                &mut state,
                &catalog,
                &entry,
                &payer_ref,
                &cost,
                CONTROLLER,
                &answer_selection(PAY),
            )
            .unwrap(),
            OptionalPaymentOutcome::Paid
        );
        assert_eq!(state.player(CONTROLLER).unwrap().life, 38);

        // Legacy serialized request without `mandatory` defaults to false.
        let legacy: OptionalPaymentRequest = serde_json::from_value(serde_json::json!({
            "stack": req.stack,
            "path": req.path,
            "payer": req.payer,
        }))
        .unwrap();
        assert!(!legacy.is_mandatory());
        assert_eq!(
            legacy
                .validate_operation(&state, &catalog, &entry)
                .unwrap_err()
                .code,
            ErrorCode::InvalidState
        );

        // Unpayable mandatory payment resolves cleanly without sacrifice or then_body.
        let sac_cost = OptionalPaymentCost::Sacrifice {
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                types_any: vec![CardType::Creature],
                ..ObjectPredicate::default()
            },
            amount: 1,
        };
        let sac_op = Operation::OfferOptionalPayment {
            payer: payer_ref.clone(),
            cost: sac_cost.clone(),
            then_body: then_body.clone(),
            else_body: Vec::new(),
            mandatory: true,
        };
        let sac_catalog = fixture_catalog_v6(vec![fixture_card(
            SOURCE_ID,
            "Mandatory Sacrifice",
            vec![CardType::Enchantment],
            Some((Vec::new(), vec![sac_op])),
        )])
        .unwrap();
        let (mut sac_state, sac_source) = setup_state(&sac_catalog, 40, 40, Vec::new());
        let sac_entry = sample_entry(sac_source, Vec::new());
        sac_state.scheduler.stack.push(sac_entry.clone());
        assert!(
            !OptionalPaymentRequest::is_payable(
                &sac_state,
                &sac_catalog,
                &sac_entry,
                &payer_ref,
                &sac_cost,
            )
            .unwrap()
        );
        let progress = OptionalPaymentRequest::resolve_unpayable_mandatory(
            &mut sac_state,
            &sac_catalog,
            &sac_entry,
            &root,
        )
        .unwrap();
        assert!(matches!(
            progress,
            EffectProgress::Complete(InstructionOutcome::Skipped)
        ));
        assert_eq!(sac_state.player(CONTROLLER).unwrap().life, 40);
        assert!(sac_state.object(sac_source).is_ok());

        // Unpayable mandatory payment with else_body executes else_body cleanly.
        let sac_else_op = Operation::OfferOptionalPayment {
            payer: payer_ref.clone(),
            cost: sac_cost.clone(),
            then_body: vec![Operation::GainLife { amount: 5 }],
            else_body: vec![Operation::GainLife { amount: 2 }],
            mandatory: true,
        };
        let sac_else_catalog = fixture_catalog_v6(vec![fixture_card(
            SOURCE_ID,
            "Mandatory Sacrifice Else",
            vec![CardType::Enchantment],
            Some((Vec::new(), vec![sac_else_op])),
        )])
        .unwrap();
        let (mut else_state, else_source) = setup_state(&sac_else_catalog, 40, 40, Vec::new());
        let else_entry = sample_entry(else_source, Vec::new());
        else_state.scheduler.stack.push(else_entry.clone());
        let else_progress = OptionalPaymentRequest::resolve_unpayable_mandatory(
            &mut else_state,
            &sac_else_catalog,
            &else_entry,
            &root,
        )
        .unwrap();
        assert!(matches!(
            else_progress,
            EffectProgress::Complete(InstructionOutcome::Applied)
        ));
        assert_eq!(else_state.player(CONTROLLER).unwrap().life, 42);
    }

    #[test]
    fn pay_energy_checks_availability_and_removes_counters() {
        use crate::game::effects::{EffectProgress, InstructionOutcome};

        let payer_ref = RecipientRef::Controller;
        let cost = OptionalPaymentCost::PayEnergy { amount: 2 };
        let op = Operation::OfferOptionalPayment {
            payer: payer_ref.clone(),
            cost: cost.clone(),
            then_body: vec![Operation::GainLife { amount: 3 }],
            else_body: Vec::new(),
            mandatory: false,
        };
        let catalog = fixture_catalog_v6(vec![fixture_card(
            SOURCE_ID,
            "Energy Payment",
            vec![CardType::Enchantment],
            Some((Vec::new(), vec![op])),
        )])
        .unwrap();
        let root = InstructionPath::flat(0).unwrap();

        // Insufficient energy (1 < 2): not payable.
        let (mut short_state, short_source) = setup_state(&catalog, 40, 40, Vec::new());
        short_state
            .add_player_counters(CONTROLLER, &PlayerCounterName::energy(), 1)
            .unwrap();
        let short_entry = sample_entry(short_source, Vec::new());
        assert!(
            !OptionalPaymentRequest::is_payable(
                &short_state,
                &catalog,
                &short_entry,
                &payer_ref,
                &cost,
            )
            .unwrap()
        );

        // Sufficient energy (3 >= 2): payable and paying removes 2 energy and runs then_body.
        let (mut state, source) = setup_state(&catalog, 40, 40, Vec::new());
        state
            .add_player_counters(CONTROLLER, &PlayerCounterName::energy(), 3)
            .unwrap();
        let entry = sample_entry(source, Vec::new());
        state.scheduler.stack.push(entry.clone());
        assert!(
            OptionalPaymentRequest::is_payable(&state, &catalog, &entry, &payer_ref, &cost,)
                .unwrap()
        );
        let req = OptionalPaymentRequest::prepare(
            &state,
            &entry,
            root,
            &payer_ref,
            &cost,
            &[Operation::GainLife { amount: 3 }],
            &[],
            false,
        )
        .unwrap()
        .unwrap();
        let progress = req
            .resume(
                &mut state,
                &catalog,
                &entry,
                CONTROLLER,
                &answer_selection(PAY),
            )
            .unwrap();
        assert!(matches!(
            progress,
            EffectProgress::Complete(InstructionOutcome::Applied)
        ));
        assert_eq!(state.player_energy(CONTROLLER).unwrap(), 1);
        assert_eq!(state.player(CONTROLLER).unwrap().life, 43);
    }
}
