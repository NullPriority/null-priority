//! Authored activation contracts and committed payment witnesses.

use serde::{Deserialize, Serialize};

use super::CounterKind;
use crate::game::events::EventId;
use crate::game::state::ObjectRef;

pub use np_card_program::artifacts::activation_requirements::{
    ActivationLimit, ActivationManaAdjustment, ActivationManaScaling, ActivationPriceOption,
    ActivationRequirements, ActivationSourcePayment, ActivationUseLimit, AttachmentActivation,
    ManaAdjustmentDirection, ManaAftermath, ManaLifeGain, PriceOptionId, SourceCounterCost,
};

/// Retain only journal references and public amounts, never hidden card identities.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum PayerCostReceipt {
    DiscardHand { count: u16, batch: Option<EventId> },
    MillOne { action: EventId },
    HalfLifeUp { basis: i32, paid: Option<EventId> },
    CommanderIdentityLife { amount: u32, paid: Option<EventId> },
    SourceChosenColorMana { color: super::ManaColor },
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct PaidActivationPrice {
    pub option: PriceOptionId,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub life_payment: Option<EventId>,
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct PaidCounterCost {
    pub object: ObjectRef,
    pub counter: CounterKind,
    pub amount: u32,
    pub removal: EventId,
}
