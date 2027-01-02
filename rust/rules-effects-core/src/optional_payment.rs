//! Forwarding facade preserving `np_rules_effects_core::optional_payment` over
//! `np_rules_effects_amounts::optional_payment`.

pub use np_rules_effects_amounts::optional_payment::{
    OPTIONAL_PAYMENT_ANSWER, OPTIONAL_PAYMENT_OBJECTS, OptionalPaymentOutcome,
};
pub use np_rules_state_data::effects::optional_payment::OptionalPaymentRequest;

use np_rules_effects_amounts::optional_payment::OptionalPaymentRequestExt as InnerExt;
use np_rules_state_data::artifacts::instruction::{Operation, OptionalPaymentCost};
use np_rules_state_data::artifacts::instruction_path::InstructionPath;
use np_rules_state_data::artifacts::{Catalog, RecipientRef};
use np_rules_state_data::scheduler::StackEntry;
use np_rules_state_data::state::{SeatId, State};
use np_rules_state_data::wire::{ChoiceSlot, Error, Selection};

use crate::EffectProgress;
use crate::amounts_host::CoreAmountsHost;
use crate::host::{EffectsCoreHost, PaymentQuote};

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
    fn prepare(host: &dyn EffectsCoreHost, state: &State, entry: &StackEntry, instruction_path: InstructionPath, payer_ref: &RecipientRef, cost: &OptionalPaymentCost, then_body: &[Operation], else_body: &[Operation], mandatory: bool) -> Result<Option<Self>, Error> {
        <Self as InnerExt>::prepare(&CoreAmountsHost(host), state, entry, instruction_path, payer_ref, cost, then_body, else_body, mandatory)
    }
    fn is_mandatory(&self) -> bool {
        <Self as InnerExt>::is_mandatory(self)
    }
    fn is_payable(host: &dyn EffectsCoreHost, state: &State, catalog: &Catalog, entry: &StackEntry, payer_ref: &RecipientRef, cost: &OptionalPaymentCost) -> Result<bool, Error> {
        <Self as InnerExt>::is_payable(&CoreAmountsHost(host), state, catalog, entry, payer_ref, cost)
    }
    fn resolve_unpayable_mandatory(host: &dyn EffectsCoreHost, state: &mut State, catalog: &Catalog, entry: &StackEntry, instruction_path: &InstructionPath) -> Result<EffectProgress, Error> {
        <Self as InnerExt>::resolve_unpayable_mandatory(&CoreAmountsHost(host), state, catalog, entry, instruction_path)
    }
    fn actor(&self) -> SeatId {
        <Self as InnerExt>::actor(self)
    }
    fn path(&self) -> &InstructionPath {
        <Self as InnerExt>::path(self)
    }
    fn validate(&self, host: &dyn EffectsCoreHost, state: &State, entry: &StackEntry, payer_ref: &RecipientRef, cost: &OptionalPaymentCost) -> Result<(), Error> {
        <Self as InnerExt>::validate(self, &CoreAmountsHost(host), state, entry, payer_ref, cost)
    }
    fn validate_operation(&self, host: &dyn EffectsCoreHost, state: &State, catalog: &Catalog, entry: &StackEntry) -> Result<(), Error> {
        <Self as InnerExt>::validate_operation(self, &CoreAmountsHost(host), state, catalog, entry)
    }
    fn slots(&self, host: &dyn EffectsCoreHost, state: &State, catalog: &Catalog, entry: &StackEntry, payer_ref: &RecipientRef, cost: &OptionalPaymentCost) -> Result<Vec<ChoiceSlot>, Error> {
        <Self as InnerExt>::slots(self, &CoreAmountsHost(host), state, catalog, entry, payer_ref, cost)
    }
    fn quote(&self, host: &dyn EffectsCoreHost, state: &State, catalog: &Catalog, entry: &StackEntry, payer_ref: &RecipientRef, cost: &OptionalPaymentCost, prefix: &Selection) -> Result<PaymentQuote, Error> {
        <Self as InnerExt>::quote(self, &CoreAmountsHost(host), state, catalog, entry, payer_ref, cost, prefix)
    }
    fn commit_payment(&self, host: &dyn EffectsCoreHost, state: &mut State, catalog: &Catalog, entry: &StackEntry, payer_ref: &RecipientRef, cost: &OptionalPaymentCost, actor: SeatId, selection: &Selection) -> Result<OptionalPaymentOutcome, Error> {
        <Self as InnerExt>::commit_payment(self, &CoreAmountsHost(host), state, catalog, entry, payer_ref, cost, actor, selection)
    }
    fn resume(self, host: &dyn EffectsCoreHost, state: &mut State, catalog: &Catalog, entry: &StackEntry, actor: SeatId, selection: &Selection) -> Result<EffectProgress, Error> {
        <Self as InnerExt>::resume(self, &CoreAmountsHost(host), state, catalog, entry, actor, selection)
    }
}
