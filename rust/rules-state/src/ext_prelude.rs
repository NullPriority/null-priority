//! Internal prelude re-exporting `np-rules-state` extension traits for method-call syntax.
#![allow(unused_imports)]

pub(crate) use crate::counters::{StateCountersExt, StateCountersExt2};
pub(crate) use crate::entry_designation::StateEntryDesignationExt;
pub(crate) use crate::exile_links::{StateExileLinksExt, StateExileLinksPureExt};
pub(crate) use crate::goad::{StateGoadExt, StateGoadPureExt};
pub(crate) use crate::host::{
    CharacteristicFactsExt, DepartureReceiptExt, PermanentStatusesExt, PhasingRecordExt,
    SoulbondPairExt, SourceContinuityHistoryExt, TimedModifierExt, ZoneDepartureExt,
    ZoneDetailsExt,
};
pub(crate) use crate::legacy::{CardLegacyExt, StateLegacyExt};
pub(crate) use crate::legacy_stack::LegacyPriorityAuthorityExt;
pub(crate) use crate::library::{StateLibraryExt, StateLibraryPureExt};
pub(crate) use crate::library_disclosure::{StateLibraryDisclosureExt, StateLibraryDisclosurePureExt};
pub(crate) use crate::links::{StateLinksExt, StateLinksPureExt};
pub(crate) use crate::mana::{StateManaExt, StateManaPureExt};
pub(crate) use crate::object_forms::{StateObjectFormsExt, StateObjectFormsPureExt};
pub(crate) use crate::objects::{CardObjectsExt, StateObjectsExt, StateObjectsPureExt};
pub(crate) use crate::play_permissions::{
    ConsumedPlayPermissionExt, ExileDesignationKindExt, GraveyardCastKindExt,
    PlayPermissionDurationExt, StatePlayPermissionsExt, StatePlayPermissionsPureExt,
    TemporaryCastTimingGrantExt,
};
pub(crate) use crate::player_counters::{PlayerCountersExt, StatePlayerCountersExt};
pub(crate) use crate::preparation::StatePreparationExt;
pub(crate) use crate::private_domains::StatePrivateDomainsExt;
pub(crate) use crate::registration::{
    GameConfigRegistrationExt, StateRegistrationExt, StateRegistrationPureExt,
};
pub(crate) use crate::rng::StateRngExt;
pub(crate) use crate::transaction::StateTransactionExt;
pub(crate) use crate::upkeep_clock::{PlayerUpkeepClockExt, StateUpkeepClockExt};
pub(crate) use crate::{CardExt, GameConfigExt, PlayerExt, StateExt, StatePureExt};
