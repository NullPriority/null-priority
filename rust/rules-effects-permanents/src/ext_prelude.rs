//! Internal prelude re-exporting local extension traits for `np-rules-effects-permanents`.

#![allow(unused_imports)]
pub(crate) use np_card_program::OperationValidateExt as _;
pub(crate) use crate::compat::{
    AttackRecipientAccessExt as _, CardDefAccessExt as _, CharacteristicFactsAccessExt as _,
    DepartureReceiptAccessExt as _, PaidCostReceiptAccessExt as _,
    SourceContinuityHistoryAccessExt as _, SoulbondPairExt as _, StateAccessExt as _,
    ZoneDepartureAccessExt as _,
};
pub(crate) use crate::basic_land_type::RequestExt as _;
pub(crate) use crate::choose_untap_lands::ChooseUntapLandsChoiceExt as _;
pub(crate) use crate::controlled_attachment_set::ControlledAttachmentChoiceExt as _;
pub(crate) use crate::copy_retarget::CopyRetargetRequestExt as _;
pub(crate) use crate::counter_kind_choice::{CounterKindChoiceExt as _, RuleExt as _};
pub(crate) use crate::counter_placement::CounterRemovalChoiceExt as _;
pub(crate) use crate::creature_type::RequestExt3 as _;
pub(crate) use crate::gain_control::ControlEffectExt as _;
pub(crate) use crate::goad::StateGoadExt as _;
pub(crate) use crate::proliferate::ProliferateChoiceExt as _;
pub(crate) use crate::soulbond::SoulbondRequestExt as _;
pub(crate) use crate::time_travel::TimeTravelChoiceExt as _;
pub(crate) use crate::tokens::AttackingTokenRequestExt as _;
