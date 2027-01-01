//! Compatibility paths for authored cast permissions and pure spell pricing.

pub use np_card_program::artifacts::cast_permissions::{
    AlternativeCastCondition, BattlefieldGrantOrigin, BattlefieldGrantTurnLimitedScope,
    BuybackAdditionalCost, CascadeGrant, CastMethod, CastPermission, CastRestriction,
    CombatWindowTurn, ExileCastTiming, FaceDownMethod, FixedAlternatePayment, FlashCondition,
    MorphAdditionalCost, SourceCastOrigin, TopOfLibraryFilter,
    conditional_flash_keyword_supported, evoke_entry_subscription, printed_sneak_price,
};
pub(crate) use np_card_program::artifacts::cast_permissions::{
    bound_evoke_permission, bound_fixed_alternate, graveyard_payment, is_noncreature_or_spider_spell, offering_subtype, priced_spell,
};
