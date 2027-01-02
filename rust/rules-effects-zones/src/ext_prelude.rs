//! Internal prelude re-exporting local extension traits for `np-rules-effects-zones`.

#![allow(unused_imports)]
pub(crate) use crate::champion::ChampionRequestExt as _;
pub(crate) use crate::choose_graveyard_return::{
    ChooseGraveyardReturnRequestExt as _, ChooseOpponentRequestExt as _,
};
pub(crate) use crate::choose_mana::ChooseManaRequestExt as _;
pub(crate) use crate::choose_option::ChooseOptionRequestExt as _;
pub(crate) use crate::committed_sacrifice::{
    CommittedSacrificePendingExt as _, SacrificeChoiceExt as _,
};
pub(crate) use crate::compat::{
    CardDefinitionExt as _, CardStateAccessExt as _, CharacteristicFactsAccessExt as _,
    DamageContinuationAccessExt as _, DepartureReceiptAccessExt as _,
    NativeDecisionReceiptAccessExt as _, PlayPermissionDurationExt as _, SourceColorsExt as _,
    StateAccessExt as _, ZoneContinuationAccessExt as _, ZoneDepartureAccessExt as _,
    ZoneProposalExt as _,
};
pub(crate) use crate::death_returns::AuraReturnExt as _;
pub(crate) use crate::exploit::ExploitRequestExt as _;
pub(crate) use crate::put_graveyard_targets_in_library::PutGraveyardTargetsInLibraryChoiceExt as _;
pub(crate) use crate::reanimation_riders::ArrivalKeywordChoiceExt as _;
pub(crate) use crate::tomb::TombRequestExt as _;
pub(crate) use np_card_program::artifacts::{
    CardDefinitionValidateExt as _, OperationValidateExt as _, TokenValidateExt as _,
};
