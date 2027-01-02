//! Extracted pure data types from `rules-runtime/src/game/artifacts/static_payment.rs`.

use serde::{Deserialize, Serialize};
use super::cost::PaidObjectCost;
use super::{AbilityId, ManaColor};
use crate::state::ObjectRef;
pub use np_card_program::artifacts::static_payment::{
    StaticCastPaymentGrant,
};

/// The active physical source, scoped component and actual paid object event.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct StaticCastPaymentSource {
    pub source: ObjectRef,
    pub ability: AbilityId,
    pub grant: StaticCastPaymentGrant,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct StaticCastPayment {
    pub authority: StaticCastPaymentSource,
    pub paid: PaidObjectCost,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub color: Option<ManaColor>,
}
