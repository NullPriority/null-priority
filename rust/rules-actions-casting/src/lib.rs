#![forbid(unsafe_code)]
#![allow(missing_docs, unused_imports, dead_code, unreachable_pub)]
//! Casting paths, offers, activations, child casts, sneak,
//! disguise, harmonize, flashback, exile-for-later, prepared casts, and land entry.
//!
//! Activations, [`host::ActionsCastingHost`], and [`data_ext`] live in the
//! sibling crate `np-rules-actions-activate` and are re-exported here to
//! preserve 100% of `np-rules-actions-casting`'s public API.

#[cfg(feature = "native-game")]
pub use crate::actions::{
    activation, cast_offers, cast_paths, child_cast, commander_flashback, disguise,
    exile_for_later, fixed_alternate, graveyard_flashback, harmonize, land_entry,
    library_top_life, prepared_cast, sneak,
};
#[cfg(feature = "native-game")]
pub use np_rules_actions_activate::{data_ext, host};

#[cfg(feature = "native-game")]
pub use np_rules_actions_activate::host::{
    ActionOutcome, ActionsCastingHost, ActiveAbilities, CharacteristicRead,
    CommittedLibraryAction, CommittedPaymentReceipt, CounterDirection, DepartureDemand,
    EffectiveCreature, EnteringAttack, EntryAim, EventTimePhase, EventTimeStamp, FundingGroup,
    FundingStep, MatchContext, NinjutsuReturnCandidate, PaidCounterRemoval,
    PaidUnblockedDeparture, PaymentPlan, PaymentQuote, PaymentWindow, PreparedWard, Price,
    PriorityContext, ProvisionalCast, QuoteDomainUpdate, QuotedSlotDomain, ReadStage,
    ResolvedCounterLeg, SpendScope, StaticCastRule, StaticPermissionSource, TargetContext,
    ZoneDraft, ZoneProgress,
};

#[cfg(feature = "native-game")]
pub(crate) use np_rules_state_data::{attachments, combat, rules_profile, sba, state, wire};

#[cfg(feature = "native-game")]
pub(crate) use np_rules_actions_activate::{artifacts, effects, events, layers, scheduler};

#[cfg(feature = "native-game")]
pub(crate) mod game {
    pub(crate) use crate::{
        actions, artifacts, attachments, combat, effects, events, layers, rules_profile, sba,
        scheduler, state, wire,
    };
    pub(crate) mod ext_prelude {
        pub(crate) use crate::data_ext::{
            ActionRuleModesExt, AttackRecipientExt, CardAccessExt, CardDefinitionExt,
            CharacteristicFactsExt, ChildManaExt, CombatStateExt, ConsumedPlayPermissionExt,
            CostDeclarationExt, DepartureReceiptExt, EventKindExt, PaidCostReceiptExt,
            PlayerAccessExt, StateAccessExt, ZoneDetailsExt, ZoneProposalExt,
        };
        pub(crate) use np_card_program::artifacts::cast_permissions::CastPermissionCardExt;
    }
}

#[cfg(feature = "native-game")]
#[path = "."]
pub(crate) mod actions {
    pub use np_rules_actions_activate::activation;
    #[path = "cast_offers.rs"]
    pub mod cast_offers;
    #[path = "cast_paths.rs"]
    pub mod cast_paths;
    #[path = "child_cast.rs"]
    pub mod child_cast;
    #[path = "commander_flashback.rs"]
    pub mod commander_flashback;
    #[path = "disguise.rs"]
    pub mod disguise;
    #[path = "exile_for_later.rs"]
    pub mod exile_for_later;
    #[path = "fixed_alternate.rs"]
    pub mod fixed_alternate;
    #[path = "graveyard_flashback.rs"]
    pub mod graveyard_flashback;
    #[path = "harmonize.rs"]
    pub mod harmonize;
    #[path = "land_entry.rs"]
    pub mod land_entry;
    #[path = "library_top_life.rs"]
    pub mod library_top_life;
    #[path = "prepared_cast.rs"]
    pub mod prepared_cast;
    #[path = "sneak.rs"]
    pub mod sneak;

    pub use np_rules_actions_activate::actions::{
        AbilityKind, Action, ActionOutcome, ActionsCastingHost, ActivationResult, Card,
        CardDefinition, CastMethod, CastPermission, Catalog, ChoiceSlot, ChoiceValue, CostSpec,
        Error, ErrorCode, GIFT_PROMISE, ManaColor, ManaPool, NOTE_SLOT, ObjectCost, ObjectRef,
        Offer, OfferId, PaidCostReceipt, PaymentQuote, Player, Price, PriorityContext,
        QuoteDomainUpdate, QuotedSlotDomain, SeatId, Selection, SpendScope, State, Target,
        TargetContext, Zone, activation_requirements, add_offer, cast_costs, choice_values,
        colored_life, declaration, definition, funding, gift_options, grouped_targets,
        live_player, object_payment, offering, payment, printed_symbol, reject, resources,
        spell_payment, stack_note_slot, submitted_stack_note, uses_native_mana_receipts,
        uses_native_prepayment_placement,
    };
    pub use np_rules_actions_activate::host::{CharacteristicRead, EscapeSlotOffer};
    pub use np_rules_state_data::actions::*;
}
