//! Internal prelude re-exporting local extension traits for
//! `np-rules-effects-private`.

#![allow(unused_imports)]
pub(crate) use crate::compat::{
    AttackRecipientAccessExt as _, CardAccessExt as _, CharacteristicFactsAccessExt as _,
    DepartureReceiptAccessExt as _, LibraryRequestAccessExt as _,
    NativeDecisionReceiptAccessExt as _, PaidCostReceiptAccessExt as _, PrivateDomainAccessExt as _,
    StateAccessExt as _, ZoneContinuationAccessExt as _, ZoneProposalAccessExt as _,
};
pub(crate) use crate::private_selection::hand_inspection::{
    HandCardFilterRuntime as _, HandInspectionMoveExt as _, HandInspectionRequestExt as _,
    RevealedHandExt as _,
};
pub(crate) use crate::private_selection::target_library_inspection::{
    TargetLibraryInspectionMoveExt as _, TargetLibraryInspectionRequestExt as _,
};
pub(crate) use crate::private_selection::{
    ApnapChoiceExt as _, ApnapMoveExt as _, PrivateChoiceExt as _, PrivateChoiceExt2 as _,
    PrivateMoveExt as _, PrivateOperandExt as _,
};
pub(crate) use crate::reveal_colored_hand::RevealColoredHandChoiceExt as _;
pub(crate) use crate::search_departed_name::RequestExt7 as _;
pub(crate) use crate::search_named::SearchNamedRequestExt as _;
pub(crate) use crate::search_partition::{PresentationExt as _, RequestExt8 as _};
