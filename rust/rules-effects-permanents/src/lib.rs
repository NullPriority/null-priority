#![forbid(unsafe_code)]
#![allow(missing_docs, clippy::all, unused_imports, unreachable_pub, dead_code)]
//! Tokens, control, attachment, copy/transform/retarget, manifest, modifier, type,
//! tap/untap, counter, proliferate, time travel, soulbond, goad, and combat-effect
//! handlers extracted from `rules-runtime/src/game/effects/`.

#[cfg(feature = "native-game")] mod compat;
#[cfg(feature = "native-game")] mod ext_prelude;
#[cfg(feature = "native-game")] pub mod host;
#[cfg(all(test, feature = "native-game"))] mod test_host;

#[cfg(feature = "native-game")]
pub use host::{
    AttachmentLink, AttachmentPurpose, AuraEntry, AuraEntryFailure, AuraEntryProgress,
    AuraPlacement, BoundAbilityBody, CombatError, CounterAmountUpdate,
    CounterDirection, CounterReceipt, EffectsPermanentsHost, EventTimeStamp, FaceDownArrival,
    LayerDuration, LayerStep, LifeBatch, MatchContext, PreparedAuraAttachment, PreparedCounters,
    ReadStage, ReplacementOffer, ResolvedCounterLeg, TargetContext, TokenBatchEntry,
    TokenBatchOutcome, TokenCreatureChoice, TokenDescriptor, TokenReplacementRuleRef, ZoneDraft,
    ZoneProgress,
};

#[cfg(feature = "native-game")]
pub use np_rules_state_data::{attachments, combat, events, layers, sba, scheduler, state, wire};
#[cfg(feature = "native-game")]
pub mod artifacts {
    pub use np_card_program::artifacts::*;
    pub use np_game_catalog::artifacts::{Catalog, activation_requirements, cast_permissions, entry, validation};
}
#[cfg(feature = "native-game")]
pub use np_rules_state_data::effects::target_reveal::EffectResultReceipt;
#[cfg(feature = "native-game")]
pub use np_rules_state_data::effects::{ApprovedOptional, ChooseDamageSourceRequest, EffectContinuation, InstructionFrame, PendingInstruction};
#[cfg(feature = "native-game")]
pub use np_card_program::vocabulary::CREATURE_SUBTYPES;

#[cfg(feature = "native-game")]
pub use self::compat::{cause, completed, effect_error, invalid_artifact, invalid_state, is_live_battlefield_object, object_operand, pending_effect};

#[cfg(feature = "native-game")]
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum InstructionOutcome {
    TargetLoses(state::SeatId),
    ControllerLoses,
    Applied,
    Skipped,
    Exhausted,
}

#[cfg(feature = "native-game")]
#[derive(Clone, Debug)]
pub enum EffectProgress {
    Complete(InstructionOutcome),
    CompleteWithReceipt { outcome: InstructionOutcome, receipt: EffectResultReceipt },
    Pending(EffectDecision),
}

#[cfg(feature = "native-game")]
#[derive(Clone, Debug)]
pub struct EffectDecision {
    pub actor: state::SeatId,
    pub continuation: EffectContinuation,
}

#[cfg(feature = "native-game")] pub mod attached_permanent;
#[cfg(feature = "native-game")] pub mod attack_modifiers;
#[cfg(feature = "native-game")] pub mod basic_land_type;
#[cfg(feature = "native-game")] pub mod choose_untap_lands;
#[cfg(feature = "native-game")] pub mod connive;
#[cfg(feature = "native-game")] pub mod controlled_attachment_set;
#[cfg(feature = "native-game")] pub mod copy_retarget;
#[cfg(feature = "native-game")] pub mod copy_transform;
#[cfg(feature = "native-game")] pub mod counter_followup;
#[cfg(feature = "native-game")] pub mod counter_kind_choice;
#[cfg(feature = "native-game")] pub mod counter_placement;
#[cfg(feature = "native-game")] pub mod creature_modifiers;
#[cfg(feature = "native-game")] pub mod creature_type;
#[cfg(feature = "native-game")] pub mod damage_recipient_tokens;
#[cfg(feature = "native-game")] pub mod earthbend;
#[cfg(feature = "native-game")] pub mod extra_combat;
#[cfg(feature = "native-game")] pub mod gain_control;
#[cfg(feature = "native-game")] pub mod gain_control_set;
#[cfg(feature = "native-game")] pub mod goad;
#[cfg(feature = "native-game")] pub mod graveyard_aura;
#[cfg(feature = "native-game")] pub mod keyword_share;
#[cfg(feature = "native-game")] pub mod land_animation;
#[cfg(feature = "native-game")] pub mod manifest;
#[cfg(feature = "native-game")] pub mod modifiers;
#[cfg(feature = "native-game")] pub mod original_retarget;
#[cfg(feature = "native-game")] pub mod proliferate;
#[cfg(feature = "native-game")] pub mod remove_from_combat;
#[cfg(feature = "native-game")] pub mod siege_defeat;
#[cfg(feature = "native-game")] pub mod soulbond;
#[cfg(feature = "native-game")] pub mod tap_state;
#[cfg(feature = "native-game")] pub mod time_travel;
#[cfg(feature = "native-game")] pub mod token_die;
#[cfg(feature = "native-game")] pub mod tokens;

#[cfg(feature = "native-game")]
pub use self::{
    basic_land_type::RequestExt, choose_untap_lands::ChooseUntapLandsChoiceExt,
    controlled_attachment_set::ControlledAttachmentChoiceExt, copy_retarget::CopyRetargetRequestExt,
    counter_kind_choice::{CounterKindChoiceExt, RuleExt}, counter_placement::CounterRemovalChoiceExt,
    creature_type::RequestExt3, gain_control::ControlEffectExt, goad::StateGoadExt,
    proliferate::ProliferateChoiceExt, soulbond::SoulbondRequestExt,
    time_travel::TimeTravelChoiceExt, tokens::AttackingTokenRequestExt,
};
#[cfg(feature = "native-game")]
pub use self::compat::SoulbondPairExt;
