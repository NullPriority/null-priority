//! Internal prelude re-exporting local extension traits for `np-rules-effects-amounts`.

#![allow(unused_imports)]
pub(crate) use crate::compat::{
    CardRefExt as _, CostDeclarationExt as _, DepartureHistoryExt as _, DepartureReceiptExt as _,
    DungeonJourneyExt as _, FactsExt as _, PaidCostReceiptExt as _, StateDataExt as _,
    StateExtraExt as _, ZoneProposalDiscardExt as _, ZoneProposalExt as _,
};
pub(crate) use crate::optional_payment::OptionalPaymentRequestExt as _;
pub(crate) use np_card_program::artifacts::OperationValidateExt as _;
