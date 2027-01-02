//! Shared internal prelude for `np-rules-effects-dispatch`.
#![allow(unused_imports)]

pub(crate) use crate::compat::{
    completed, effect_error, effect_mana_slot, invalid_state, madness_cast_slot, match_context,
    pending_effect, CardAccessExt as _, CardDefAccessExt as _, CharacteristicFactsAccessExt as _,
    CostDeclarationAccessExt as _, DepartureReceiptAccessExt as _,
    LibraryRevealReceiptAccessExt as _, PlayPermissionDurationExt as _, DamageSourceAccessExt as _, StateAccessExt as _, StateMoreExt,
    ZoneContinuationAccessExt as _, ZoneProposalAccessExt as _,
};
pub(crate) use crate::dispatch::*;
pub(crate) use crate::exec::*;
pub(crate) use crate::helpers::*;
pub(crate) use crate::host::*;
pub(crate) use crate::targets::*;
pub(crate) use crate::types::*;

pub(crate) use np_card_program::admission::invalid_artifact;
pub(crate) use np_card_program::artifacts::effect_operands::CanonicalEffect;
pub(crate) use np_card_program::artifacts::instruction::{
    ChooseDamageSourceOutcome, ChooseDamageSourcePredicate, ConniveCardRef, ConnivePlayerRef,
    CopySpecOrigin, DeathExileScope, DestroyAllFollowup, EventObjectRef, LinkedReturnDestination,
    PublicZoneFollowup, PublicZoneFollowupAction, PublicZoneSelection, SetLifeTotalValue,
    SourceLifeExchangeCharacteristic, StackCopyTargetMode, TemporaryCopyScope,
};
pub(crate) use np_card_program::artifacts::instruction_path::{InstructionBranch, InstructionPath};
pub(crate) use np_card_program::artifacts::library::LibraryInstruction;
pub(crate) use np_card_program::artifacts::quantity::{AmountExpr, ObjectRead, QueryReduction};
pub(crate) use np_card_program::artifacts::{
    AbilityDefinition, AbilityId, AbilityKind, ActivationResult, CardId, CardType,
    ControllerRelation, CounterKind, Keyword, ManaColor, ManaCost, ObjectPredicate, Operation,
    RecipientRef, TargetRequirement,
};
pub(crate) use np_card_program::vocabulary::activation::stack_activation;
pub(crate) use np_rules_state_data::artifacts::Catalog;
pub(crate) use np_rules_state_data::effects::target_reveal::EffectResultReceipt;
pub(crate) use np_rules_state_data::effects::{
    ApprovedOptional, ChooseDamageSourceRequest, EffectContinuation, InstructionFrame,
    PendingInstruction,
};
pub(crate) use np_rules_state_data::events::occurrences::TriggerReceiptId;
pub(crate) use np_rules_state_data::events::{
    DamageContinuation, DamageProposal, EventId, EventKind, ZoneArrival, ZoneChoice,
    ZoneContinuation, ZoneProposal,
};
pub(crate) use crate::compat::ZoneContinuationAccessExt as _;
pub(crate) use np_rules_state_data::scheduler::{StackEntry, StackKind};
pub(crate) use np_rules_state_data::state::{
    GameResult, ObjectRef, PrivateDomain, PrivateZoneScope, SeatId, StackId, State, Zone,
};
pub(crate) use np_rules_state_data::wire::{
    ChoiceSlot, ChoiceValue, Error, ErrorCode, ErrorContext, Selection, Target,
};
pub(crate) use serde::{Deserialize, Serialize};
