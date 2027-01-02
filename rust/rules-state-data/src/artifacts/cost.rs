//! Extracted pure data types from `rules-runtime/src/game/artifacts/cost.rs`.

use serde::{Deserialize, Serialize};
use std::collections::BTreeSet;
use super::action_targets::{DamageShare, DeclaredTargetGroup};
use super::activation_requirements::{PaidActivationPrice, PaidCounterCost};
use super::cast_permissions::CastMethod;
use super::selected_cost::{PayerAccess, SelectedOperation, SourceRelation};
use super::{AbilityId, ManaBundle, ManaColor};
use crate::events::{DamageSource, EventId};
use crate::state::{
    ConsumedPlayPermission, ObjectRef, PlayPermissionId, SeatId, SpentManaPortion, Zone,
};
use crate::wire::{Error, ErrorCode};
pub use np_game_types::identity::{CostSlotId, ModeId};
pub use np_card_program::artifacts::cost::{
    AlternativeCostOption, AnnouncedXLimit, BargainCostSpec, CastModeLimitCondition,
    CastModeLimitSpec, CasualtyCostSpec, ConspireCostSpec, CostPaymentModifier, CostSpec,
    EntwineCostSpec, EscalateCostSpec, EscalateKind, ExtendedManaCost, GiftCostSpec, GiftKind,
    KickerEntryCounterSpec, KickerEntryKeyword, ModeManaPriceSpec, ObjectCost,
    PaidEntryCopyCostSpec, PaidEntryCopyKeyword, PerTargetManaCost, RepeatableAddon,
    RepeatableModeSpec, ReplicateCostSpec, SpecialManaSymbol, SpliceCostSpec, SpliceQuality,
    SpliceTapCostSpec, SpliceZoneChangeOp, SpliceZoneChangeSpec, checked_mana_cost_add,
    checked_mana_cost_mul, checked_mana_cost_total_value, checked_mana_cost_value,
    parse_special_mana_symbol, saturating_mana_cost_sub_generic, validate_priced_mana_input,
};

/// Declared Conspire payment binding one `instance_id` to two tapped creatures (CR 702.78).
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct ConspirePayment {
    pub instance_id: String,
    pub creatures: [ObjectRef; 2],
}

/// Declared Casualty payment binding one `instance_id` to a sacrificed creature (CR 702.153).
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct CasualtyPayment {
    pub instance_id: String,
    pub creature: ObjectRef,
}

/// One revealed CR 702.47 Splice card payment committed onto a host spell.
///
/// `source` is the exact hand-card incarnation (which remains in its owner's
/// hand per CR 702.47d), `card` is its definition id for resolution lookup, and
/// `cost_objects` records any distinct objects tapped or moved to pay a
/// nonmana splice cost.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct SplicePayment {
    pub source: ObjectRef,
    pub card: super::CardId,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub cost_objects: Vec<ObjectRef>,
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct DeclaredAddon {
    pub slot: CostSlotId,
    pub repetitions: u32,
}

/// The declared payment branch for the printed special mana symbols.
/// The single-symbol alternatives retain their historical wire.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum PrintedSymbolPayment {
    Mana { color: super::ManaColor },
    Life,
    Aggregate {
        generic: u16,
        colored: [u16; 6],
        snow: u16,
        life: u32,
    },
}

/// Choice data bound by the authoritative action declaration. X and optional
/// price commitments belong on this same declaration when those variants ship.
#[derive(Clone, Debug, Default, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct CostDeclaration {
    pub objects: Vec<ObjectCostChoice>,
    #[serde(default, skip_serializing_if = "CastMethod::is_printed")]
    pub cast_method: CastMethod,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub play_permission: Option<PlayPermissionId>,
    /// Resolution-only authority is distinct from a consumed public play grant.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub resolution_parent: Option<crate::state::StackId>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub announced_x: Option<u32>,
    /// Only a verified retained record can carry Y. No current spell grants it.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub announced_y: Option<u32>,
    #[serde(default, skip_serializing_if = "is_false")]
    pub kicker_paid: bool,
    #[serde(default, skip_serializing_if = "std::ops::Not::not")]
    pub entwine_paid: bool,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub mode: Option<ModeId>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub declared_modes: Vec<ModeId>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub addons: Vec<DeclaredAddon>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub target_groups: Vec<DeclaredTargetGroup>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub damage_shares: Vec<DamageShare>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub gift_recipient: Option<SeatId>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub alternative_option: Option<u8>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub conspire_paid: Vec<ConspirePayment>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub bargain_sacrifice: Option<ObjectRef>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub casualty_paid: Vec<CasualtyPayment>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub splice_paid: Vec<SplicePayment>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub waterbend: Option<WaterbendPayment>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub payer_cost: Option<super::activation_requirements::PayerCostReceipt>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub colored_life_sources: Vec<crate::actions::colored_life::Authority>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub printed_symbol: Option<PrintedSymbolPayment>,
}

/// Locked before payment, independent of subsequent changes to cost modifiers.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct WaterbendPayment {
    pub adjusted_generic: u16,
    pub taps: Vec<(ObjectRef, EventId)>,
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct ObjectCostChoice {
    pub slot: CostSlotId,
    #[serde(default, skip_serializing_if = "is_zero")]
    pub occurrence: u16,
    pub object: ObjectRef,
}

/// Exact old incarnation and committed paid-departure event, never a current
/// object search or an unverified caller-supplied observation.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct PaidObjectCost {
    pub slot: CostSlotId,
    #[serde(default, skip_serializing_if = "is_zero")]
    pub occurrence: u16,
    pub object: ObjectRef,
    pub departure_event: EventId,
    #[serde(default, skip_serializing_if = "is_false")]
    pub tap_paid: bool,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct PaidGrantedPlay {
    pub permission: ConsumedPlayPermission,
    pub arrival: EventId,
}

/// Sealed after authoritative payment. The announced source is the original
/// incarnation before moving to stack or paying a source cost.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct PaidCostReceipt {
    pub payer: SeatId,
    pub announced_source: ObjectRef,
    pub ability: AbilityId,
    pub declaration: CostDeclaration,
    pub mana_spent: ManaBundle,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub spent_sources: Vec<SpentManaPortion>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub default_destination: Option<Zone>,
    #[serde(default, skip_serializing_if = "is_false")]
    pub intrinsic_counter_prohibition: bool,
    pub objects: Vec<PaidObjectCost>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub source_damage: Option<DamageSource>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub source_payment: Option<PaidObjectCost>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub counter: Option<PaidCounterCost>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub activation_price: Option<PaidActivationPrice>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub granted_play: Option<PaidGrantedPlay>,
}

pub fn is_false(value: &bool) -> bool {
    !*value
}

pub fn is_zero(value: &u16) -> bool {
    *value == 0
}
