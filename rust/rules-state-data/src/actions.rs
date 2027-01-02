//! Extracted pure data types from `rules-runtime/src/game/actions.rs`.

pub mod colored_life;
pub mod land_entry;
pub mod payment;
pub mod resolution_payment;
pub mod rules;

pub use self::colored_life::{Authority as ColoredLifeAuthority, Payment as ColoredLifePayment};
pub use self::land_entry::LandAnnouncement;
pub use self::payment::QuotedManaPrice;
pub use self::resolution_payment::{ResolutionManaRequest, WardPaymentCost, WardPaymentRequest};
pub use self::rules::{ActionRuleModes, AnnouncementTiming, CastSourcePlacement, LegendarySorceryRule};
pub use crate::artifacts::cost::PaidCostReceipt;

use super::artifacts::activation_requirements::{PaidActivationPrice, PriceOptionId};
use super::artifacts::cast_permissions::{CastMethod, CastPermission};
use super::artifacts::cost::{
    CostDeclaration, CostSlotId, CostSpec, ObjectCost, ObjectCostChoice, PaidGrantedPlay,
    PaidObjectCost};
use super::artifacts::selected_cost::SelectedCost;
use super::artifacts::{AbilityKind, ActivationResult, CardDefinition, Catalog, ManaColor, TargetRequirement};
use super::events::{
    DepartureCause, EventId, EventKind, PaidDepartureKind, ZoneArrival,
    ZoneProposal};
use super::scheduler::{ProgramRef, StackKind, StackObject};
use super::state::{
    Card, ConsumedPlayPermission, ManaPool, ObjectId, ObjectRef, PlayPermissionId, Player, SeatId, State,
    Zone};
use super::wire::{
    Action, ChoiceSlot, ChoiceValue, Error, ErrorCode, ErrorContext, Offer, OfferId, Selection,
    Target};
use std::collections::BTreeSet;

/// Optional exact text authored by the authenticated player of a stack action.
#[derive(Clone, Debug, Eq, PartialEq, serde::Deserialize, serde::Serialize)]
#[serde(deny_unknown_fields)]
pub struct StackNote {
    pub author: SeatId,
    pub text: String}
