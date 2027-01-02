//! Re-exported extension traits used by the extracted board effect host adapters.

#![allow(unused_imports)]

pub(crate) use np_rules_combat::combat::{
    AttackAssignmentExt, AttackRecipientExt, BlockingRequirementExt, CombatRuleModesExt,
    CombatStateExt,
};
pub(crate) use np_rules_events_zones::events::entry_precommit::EntryPlanExt;
pub(crate) use np_rules_events_core::event_time_index::{EventTimeIndexExt, TimeKeyExt};
pub(crate) use np_rules_events_core::modifiers::{CatalogModifierExt, ScopedPreventionRuleExt};
pub(crate) use np_rules_events_core::replacement_order::EventPathExt;
pub(crate) use np_rules_events_core::subscriptions::{
    DrawHistoryExt, TriggerUsageExt, ZoneDetailsSubscriptionsExt,
};
pub(crate) use np_rules_events_core::triggers::TriggerStateExt;
pub(crate) use np_rules_events_domains::damage::{
    DamageBasisExt, DamageContinuationExt, DamageProtectionFactsExt, DamageSourceExt,
    ModifierStateExt, NewDamageModifierExt, SourceColorsExt,
};
pub(crate) use np_rules_events_domains::life_replacement::TurnGainProhibitionExt;
pub(crate) use np_rules_events_departures::events::departures::{
    DepartureHistoryExt, DepartureReceiptExt, DepartureRowExt, PrivateZoneLinkExt,
    ZoneDepartureDeparturesExt,
};
pub(crate) use np_rules_events_occurrences::occurrences::TriggerContextExt;
pub(crate) use np_rules_events_occurrences::turn_occurrences::TurnOccurrencesExt;
pub(crate) use np_rules_events_departures::events::destruction_regeneration::{
    DestructionContinuationExt, RegenerationStateExt,
};
pub(crate) use np_rules_events_departures::events::library_disclosure::LibraryRevealReceiptExt;
pub(crate) use np_rules_events_zones::events::zone::{
    EventKindExt, ZoneBasisExt, ZoneContinuationExt, ZoneDetailsZoneExt, ZoneOptionsExt,
    ZoneProposalExt,
};
pub(crate) use np_rules_layers::{
    CharacteristicFactsExt, CopyValuesExt, PermanentStatusesExt, PhaseReturnExt,
    PhasingLifecycleExt, PhasingRecordExt, SoulbondPairExt, SourceContinuityHistoryExt,
    TimedModifierExt,
};
pub(crate) use np_rules_state::{
    CardLegacyExt, CardObjectsExt, GameConfigRegistrationExt, LegacyPriorityAuthorityExt,
    PlayerCountersExt, PlayerUpkeepClockExt, StateCountersExt, StateCountersExt2,
    StateEntryDesignationExt, StateExileLinksExt, StateExt, StateGoadExt, StateLegacyExt,
    StateLibraryDisclosureExt, StateLibraryExt, StateLinksExt, StateManaExt,
    StateObjectFormsExt, StateObjectsExt, StatePlayPermissionsExt, StatePlayerCountersExt,
    StatePreparationExt, StatePrivateDomainsExt, StateRegistrationExt, StateRngExt,
    StateTransactionExt, StateUpkeepClockExt, StatePureExt, StateExileLinksPureExt, StateGoadPureExt, StateLibraryPureExt, StateLibraryDisclosurePureExt, StateLinksPureExt, StateManaPureExt, StateObjectFormsPureExt, StateObjectsPureExt, StatePlayPermissionsPureExt, StateRegistrationPureExt };
