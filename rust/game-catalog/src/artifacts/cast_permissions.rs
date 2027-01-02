//! Compatibility paths for authored cast permissions and pure spell pricing.

pub use np_card_program::artifacts::cast_permissions::{
    AlternativeCastCondition, BattlefieldGrantOrigin, BattlefieldGrantTurnLimitedScope,
    BuybackAdditionalCost, CascadeGrant, CastMethod, CastPermission, CastRestriction,
    CombatWindowTurn, ExileCastTiming, FaceDownMethod, FixedAlternatePayment, FlashCondition,
    MorphAdditionalCost, SourceCastOrigin, TopOfLibraryFilter,
    bound_evoke_permission, bound_fixed_alternate, conditional_flash_keyword_supported,
    evoke_entry_subscription, graveyard_payment, is_noncreature_or_spider_spell,
    offering_subtype, priced_spell, printed_sneak_price,
};
