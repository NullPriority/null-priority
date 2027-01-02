//! Authored instruction contracts and live characteristic matching.

use super::CardType;
use np_rules_layers::{CharacteristicFacts, CharacteristicFactsExt as _};

pub use np_card_program::artifacts::instruction::{
    AirbendSubjects, AnnouncedTargetMove, AttachedDestructionScope,
    AttachmentReturnGraveyardScope, AttachmentReturnTiming, AttackDestinationScope,
    AttackerCount, AttackingTokenSource, BasicLandTypeTargetSet, BoundedHandCastLimit,
    BoundedHandCastOrigin, CastBenefit, CastPermissionGrant, ChooseDamageSourceOutcome,
    ChooseDamageSourcePredicate, ChooseGraveyardReturnSpec, ChosenCreatureTypeResult,
    ColoredHandFollowup, CombatKeywordSuite, ConniveCardRef, ConnivePlayerRef, ControlTarget,
    CopySpecOrigin, CounterKind, CounterKeyword, CounterPaymentResult, CounterSetFollowup,
    CounterSpellCondition, CounterSpellGuard, CounterTargetDestination, CreatureClauseAction,
    CreatureCohortModifierPlan, CreatureDamageCohort, CreatureDestructionCondition,
    CreatureModifierPlan, CreatureSubtypeSet, CreatureTypeAmount, CreatureTypeChoiceEffect,
    CreatureTypeTargetSet, CurrentTurnGraveyardReturn, DamagePreventionKind,
    DamagePreventionMode, DamagePreventionSubject, DamageRedirectionDestination,
    DamageRedirectionScope, DeathExileResult, DeathExileScope, DelayedFixedObjectAction,
    DelayedObjectBinding, DelayedScheduleTiming, DestroyAllFollowup, DrawOffer,
    DrawOfferResult, DrawOfferSeats, DrawResultSource, EntrantPowerEffect, EntryCounterOperand,
    EventCounterBinding, EventObjectRef, EventPlusOneCounterAmount, ExchangePermanentRef,
    ExtraCombatPhaseMode, ExtraCombatPlan, ExtraCombatRider, ExtraCombatUntapScope,
    FlexibleManaPrice, GoadCreatureScope, GraveyardExileCopies, GraveyardExileLife,
    GraveyardReturnActor, GraveyardReturnDestination, GraveyardSpellExile, GraveyardSpellOwner,
    GraveyardSpellPayment, GraveyardSpellSource, GraveyardTargetScope, HandChooser,
    HandInspectionAction, HandInspectionTarget, HandVisibility, InvestigateCount,
    LandAnimationBase, LinkedBattlefieldSet, LinkedBlinkArrival, LinkedBlinkSubject,
    LinkedDeathCastPhase, LinkedEntryCounter, LinkedExileSubject, LinkedReturnDestination,
    ManaRetention, MixedOwnerDestination, MultiTargetCounterAmount, MultipliedStat,
    MultiplyStatsTarget, NextCastSpellScope, NextSpellCostAmount, NextSpellCostDuration,
    NextSpellCostGrant, NextTurnCreatureChange, NextUncounterableScope, Operation,
    OptionalHandRedrawPlan, OptionalPaymentCost, PowerDamageParticipantRef, PublicDrawCount,
    PublicObjectChoice, PublicZoneFollowup, PublicZoneFollowupAction, PublicZoneRelationAxis,
    PublicZoneSeatScope, PublicZoneSelection, RandomGraveyardCount, RandomGraveyardSubject,
    ReanimateCreatureRider, ReanimateDelayedDeparture, ReanimateDeparture, ReanimateEndStep,
    ReanimateFollowup, ReanimateHasteDuration, ReanimateReturnController,
    ReanimateSubtypeBonusTokens, ReanimateTransformOverride, ReanimatedForm, RecipientRef,
    RecycleLibraryPlacement, RemoveFromCombatSubject, SameNameExileScope, SetLifeTotalValue,
    ShieldAftermath, SourceAttachmentRelation, SourceCostCharacteristic,
    SourceLifeExchangeCharacteristic, StackCopySource, StackCopyTargetMode,
    SubtypeSetRecipients, SupportSourceContext, SweepManaValue, TargetBoundSelection,
    TargetLibraryInspectionMode, TemporaryCastTimingScope, TemporaryCopyScope, TokenCleanup,
    TokenCopyBatchSubjects, TokenCopyException, TokenCreationOptions, TokenKeywordDuration,
    TokenPlayerMeasure, TombChoiceRoom, TopLibraryCast, TurnSkipScope,
    UntapLandsControllerScope, UntapSnapshotScope, UpkeepUnitCost, validate_cast_benefits,
};

pub trait NextCastSpellScopeExt: Sized {
    fn matches_facts(self, facts: &CharacteristicFacts) -> bool;
}

impl NextCastSpellScopeExt for NextCastSpellScope {
    fn matches_facts(self, facts: &CharacteristicFacts) -> bool {
        match self {
            Self::Creature => facts.has_type(CardType::Creature),
            Self::Noncreature => !facts.has_type(CardType::Creature),
            Self::InstantOrSorcery => {
                facts.has_type(CardType::Instant) || facts.has_type(CardType::Sorcery)
            }
            Self::Lesson => facts
                .subtypes
                .iter()
                .any(|subtype| subtype.eq_ignore_ascii_case("lesson")),
            Self::Any => true,
        }
    }
}
