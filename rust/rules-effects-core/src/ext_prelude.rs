//! Internal prelude re-exporting local extension traits for `np-rules-effects-core`.

#![allow(unused_imports)]
pub(crate) use crate::compat::{
    AllocatedDamageExt as _, CardDefExt as _, CardRefExt as _, CostDeclarationExt as _,
    DepartureHistoryExt as _, DepartureReceiptExt as _, DungeonJourneyExt as _, FactsExt as _,
    LibraryRevealReceiptExt as _, PaidCostReceiptExt as _, SourceColorsBitExt as _,
    StateDataExt as _, AttackRecipientExt as _, DepartureReceiptDamageExt as _, StateExtraExt as _, ZoneContinuationExt as _, ZoneProposalDiscardExt as _, ZoneProposalExt as _,
};
pub(crate) use crate::optional::{
    OptionalBranchExt as _, OptionalManaRequestExt as _, OptionalRequestExt as _,
};
pub(crate) use crate::optional_payment::OptionalPaymentRequestExt as _;
pub(crate) use np_card_program::artifacts::OperationValidateExt as _;
pub(crate) use np_card_program::artifacts::cast_permissions::CastPermissionCardExt as _;
pub(crate) use np_card_program::artifacts::cast_watch::SagaCastRiderExt as _;
