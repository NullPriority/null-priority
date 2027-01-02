//! Internal prelude re-exporting local extension traits for `np-rules-effects-permissions`.

#![allow(unused_imports)]
pub(crate) use crate::bounded_hand_cast::BoundedHandCastRequestExt as _;
pub(crate) use crate::cast_targeted_graveyard::CastTargetedGraveyardRequestExt as _;
pub(crate) use crate::compat::{
    CharacteristicFactsAccessExt as _, DepartureReceiptAccessExt as _,
    NativeDecisionReceiptAccessExt as _, NextCastSpellScopeAccessExt as _, StateAccessExt as _,
    ZoneContinuationAccessExt as _, ZoneDetailsAccessExt as _, ZoneProposalAccessExt as _,
};
pub(crate) use crate::delayed::{
    DelayClockExt as _, DelayedCleanupKindExt as _, DelayedTriggerExt as _, RegistrationExt as _,
};
pub(crate) use crate::spell_names::{ResolvingSpellNamesExt as _, SpellNameLedgerExt as _};
pub(crate) use np_card_program::artifacts::cast_permissions::CastPermissionCardExt as _;
pub(crate) use np_card_program::artifacts::cast_watch::SagaCastRiderExt as _;
