//! Internal prelude re-exporting crate-local extension traits for
//! `np-rules-effects-library`.

#![allow(unused_imports)]
pub(crate) use crate::compat::{
    CardDefAccessExt as _, CharacteristicFactsAccessExt as _, DepartureReceiptAccessExt as _,
    LibraryRevealReceiptAccessExt as _, PlayPermissionDurationExt as _, StateAccessExt as _,
    ZoneContinuationAccessExt as _, ZoneProposalAccessExt as _,
};
pub(crate) use crate::clash::RequestExt2 as _;
pub(crate) use crate::discard_draw_up_to::DiscardDrawUpToChoiceExt as _;
pub(crate) use crate::discard_hands::{DiscardHandsMoveExt as _, RequestExt5 as _};
pub(crate) use crate::draws::DrawHoldExt as _;
pub(crate) use crate::exile_top_choose::ChooseExiledForPlayRequestExt as _;
pub(crate) use crate::library_piles::{PileRequestExt as _, RoundExt as _, WindowExt as _};
