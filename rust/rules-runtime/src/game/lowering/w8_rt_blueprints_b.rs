//! W8_HOOKLIST:
//! Wave 8S Runtime Blueprint Suite B (`w8_rt_blueprints_b`) — concrete,
//! strictly-typed Wave 9 implementation blueprint structs, exhaustive validator
//! functions, privacy/determinism/rollback invariant checkers, and 8 focused
//! unit tests covering the next 6 `ge50` families (~600 cards est):
//!   1. `cast.cost` / `additional spell price` (183 + 121)
//!   2. `scalar_effect_amount` origins (120)
//!   3. `public condition` envelopes (88)
//!   4. `choose_cards_apnap` players (78)
//!   5. `fixed_hand_inspection` (71)
//!   6. `other-zone activation` graveyard return (66)
//!
//! 1. Module registration in `rust/rules-runtime/src/game/lowering/mod.rs`:
//!    ```ignore
//!    #[allow(dead_code)]
//!    pub mod w8_rt_blueprints_b;
//!    ```
//!
//! 2. Companion parser modules (read-only references; zero edits here):
//!    - `lowering/w8_cost_addons.rs` -> `CastCostBlueprint`
//!    - `lowering/w8_scalar_amounts.rs` -> `ScalarAmountBlueprint`
//!    - `lowering/w8_pub_conditions.rs` -> `PubCondBlueprint`
//!    - `lowering/w8_apnap_players.rs` -> `ApnapBlueprint`
//!    - `lowering/w8_hand_inspection.rs` -> `HandInspectionBlueprint`
//!    - `lowering/w8_other_zone_act.rs` -> `GraveyardReturnBlueprint`
//!
//! 3. Wave 9 runtime target wiring:
//!    - `artifacts/cost.rs`: `CastCostBlueprint` -> `CostSpec` / `RepeatableAddon` /
//!      `CastCostModifier`, verified by `compute_cast_cost_total` and
//!      `check_cast_cost_rollback_invariant`.
//!    - `artifacts/quantity.rs`: `ScalarAmountBlueprint` -> `BoundAmountRef` /
//!      `QueryDomain` and `PubCondBlueprint` -> `PublicCondition`, verified by
//!      `evaluate_scalar_amount_blueprint`, `check_scalar_privacy_invariant`,
//!      `evaluate_pub_cond_blueprint`, and `check_pub_cond_determinism_invariant`.
//!    - `artifacts/private_selection.rs`: `ApnapBlueprint` -> `ApnapSelection`
//!      + APNAP turn-order scheduler, verified by `resolve_apnap_order` and
//!      `check_apnap_privacy_and_determinism`.
//!    - `effects/w9_hand_inspection.rs`: `HandInspectionBlueprint` ->
//!      `Operation::InspectHandAndAct`, verified by
//!      `check_hand_inspection_privacy_invariant` and
//!      `check_hand_inspection_rollback_invariant`.
//!    - `artifacts/activation.rs`: `GraveyardReturnBlueprint` ->
//!      `ActivationSpec` / `ActivationAccess`, verified by
//!      `check_graveyard_return_privacy_and_ownership` and
//!      `check_graveyard_return_rollback_invariant`.
//!
//! Zero-compile additive standalone module: zero edits to existing files,
//! zero `todo!`/`unimplemented!`, zero card-name dispatch, strict
//! `#[serde(deny_unknown_fields)]` on every blueprint struct/enum, explicit
//! `schema_version >= 6` gating, and local 2-arg `has_exact_keys`.

#![allow(dead_code)]

use std::collections::{BTreeMap, BTreeSet};

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

use crate::game::artifacts::activation::ActivationAccess;
use crate::game::artifacts::cost::{
    CostSlotId, ModeId, checked_mana_cost_add, checked_mana_cost_mul, checked_mana_cost_value,
    saturating_mana_cost_sub_generic,
};
use crate::game::artifacts::instruction::CounterKind;
use crate::game::artifacts::private_selection::{ApnapAction, ApnapZone};
use crate::game::artifacts::quantity::{
    AmountArithmetic, EffectiveStat, ObjectRead, PaidObjectCharacteristic,
};
use crate::game::artifacts::{CardType, ManaColor, ManaCost};
use crate::game::state::{ObjectRef, SeatId, Zone};
use crate::game::wire::{Error, ErrorCode};

use super::context::{LoweringError, LoweringResult};

// ---------------------------------------------------------------------------
// Constants & shared local helpers
// ---------------------------------------------------------------------------

pub const MIN_W9_BLUEPRINT_SCHEMA_VERSION: u16 = 6;

pub const FAMILY_CAST_COST_CARDS_EST: u32 = 304;
pub const FAMILY_SCALAR_AMOUNT_CARDS_EST: u32 = 120;
pub const FAMILY_PUB_COND_CARDS_EST: u32 = 88;
pub const FAMILY_APNAP_PLAYERS_CARDS_EST: u32 = 78;
pub const FAMILY_HAND_INSPECTION_CARDS_EST: u32 = 71;
pub const FAMILY_GRAVEYARD_RETURN_CARDS_EST: u32 = 66;

pub const MAX_AETHERDRIFT_SPEED: u8 = 4;
pub const MAX_MANA_COLOR_COUNT: u8 = 5;
pub const REVEAL_SELECTED_THREE_LIMIT: usize = 3;

const BLUEPRINT_ENVELOPE_KEYS: &[&str] = &["family", "payload", "schema_version"];

/// Local 2-arg exact-key checker (independent of `cast_permissions` / `context` arity).
pub fn has_exact_keys(map: &Map<String, Value>, expected: &[&str]) -> bool {
    map.len() == expected.len() && expected.iter().all(|key| map.contains_key(*key))
}

const fn zero_mana_cost() -> ManaCost {
    ManaCost {
        generic: 0,
        colored: [0; 6],
    }
}

fn is_nonzero_mana(cost: ManaCost) -> bool {
    cost.generic != 0 || cost.colored.iter().any(|&pips| pips != 0)
}

fn lower_err(msg: impl Into<String>) -> LoweringError {
    LoweringError::native(msg)
}

fn wire_err(code: ErrorCode, msg: impl Into<String>) -> Error {
    Error::new(code, msg)
}

fn require_v6(schema_version: u16, label: &str) -> LoweringResult<()> {
    if schema_version < MIN_W9_BLUEPRINT_SCHEMA_VERSION {
        return Err(lower_err(format!(
            "{label} requires schema_version >= {MIN_W9_BLUEPRINT_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    Ok(())
}

fn is_valid_ident(raw: &str) -> bool {
    !raw.is_empty()
        && raw.len() <= 192
        && raw
            .bytes()
            .all(|b| b.is_ascii_alphanumeric() || matches!(b, b'_' | b'-' | b':' | b'.'))
}

// ---------------------------------------------------------------------------
// 1. `cast.cost` / `additional spell price` (183 + 121)
// ---------------------------------------------------------------------------

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum PaidCopyKeywordBlueprint {
    Offspring,
    Squad,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum CastAddonKindBlueprint {
    PaidEntryCopy {
        keyword: PaidCopyKeywordBlueprint,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        exile_graveyard_per_payment: Option<u16>,
    },
    Splice {
        arcane_only: bool,
        has_zone_change: bool,
        has_tap: bool,
    },
    PerTargetMana {
        free_targets: u16,
    },
    BargainSacrifice,
    Entwine {
        mode_ids: [ModeId; 2],
    },
    PairedKicker {
        secondary_mana: ManaCost,
    },
    Spree {
        mode_costs: BTreeMap<ModeId, ManaCost>,
    },
    Replicate {
        aura_spell: bool,
    },
    Casualty {
        minimum_power: u16,
    },
    Conspire,
    AlternativeAdditional {
        branch_count: u8,
    },
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum CastCostModifierKindBlueprint {
    FlatGenericDelta { delta: i32 },
    TargetedGenericDelta { delta: i32, caster_scoped: bool },
    DistinctTargetGenericDelta { per_target_delta: i32 },
    LifeSurcharge { amount: u32 },
    PartialManaReduction { reduction: ManaCost },
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct CastCostBlueprint {
    pub schema_version: u16,
    pub slot: CostSlotId,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub addon: Option<CastAddonKindBlueprint>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub base_addon_mana: Option<ManaCost>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub modifier: Option<CastCostModifierKindBlueprint>,
    pub repeatable: bool,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub max_repetitions: Option<u16>,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct CastCostPaymentPlan {
    pub base_mana: ManaCost,
    pub addon_mana: ManaCost,
    pub total_generic_delta: i32,
    pub life_paid: u32,
    pub committed_slots: Vec<CostSlotId>,
    pub departed_objects: Vec<ObjectRef>,
    pub selected_modes: Vec<ModeId>,
}

pub fn validate_cast_cost_blueprint(bp: &CastCostBlueprint) -> LoweringResult<()> {
    require_v6(bp.schema_version, "cast_cost_blueprint")?;
    if bp.addon.is_none() && bp.modifier.is_none() {
        return Err(lower_err(
            "cast_cost_blueprint must specify at least an addon or a modifier",
        ));
    }
    if bp.slot == CostSlotId::SOURCE {
        return Err(lower_err(
            "cast_cost_blueprint cannot reserve CostSlotId::SOURCE for cast addons",
        ));
    }
    if let Some(max_rep) = bp.max_repetitions {
        if !bp.repeatable {
            return Err(lower_err(
                "cast_cost_blueprint max_repetitions requires repeatable == true",
            ));
        }
        if max_rep == 0 {
            return Err(lower_err(
                "cast_cost_blueprint max_repetitions must be >= 1",
            ));
        }
    }
    if let Some(addon) = &bp.addon {
        match addon {
            CastAddonKindBlueprint::PaidEntryCopy {
                exile_graveyard_per_payment,
                ..
            } => {
                if bp.base_addon_mana.is_none() {
                    return Err(lower_err("paid_entry_copy requires base_addon_mana"));
                }
                if matches!(exile_graveyard_per_payment, Some(0)) {
                    return Err(lower_err(
                        "paid_entry_copy.exile_graveyard_per_payment must be >= 1",
                    ));
                }
            }
            CastAddonKindBlueprint::Splice {
                has_zone_change,
                has_tap,
                ..
            } => {
                if bp.base_addon_mana.is_none() && !has_zone_change && !has_tap {
                    return Err(lower_err(
                        "splice blueprint requires mana, zone_change, or tap payment",
                    ));
                }
            }
            CastAddonKindBlueprint::PerTargetMana { free_targets } => {
                if *free_targets == 0 || bp.base_addon_mana.is_none() {
                    return Err(lower_err(
                        "per_target_mana requires free_targets >= 1 and base_addon_mana",
                    ));
                }
            }
            CastAddonKindBlueprint::BargainSacrifice | CastAddonKindBlueprint::Conspire => {
                if bp.repeatable {
                    return Err(lower_err(
                        "bargain/conspire additional costs are non-repeatable",
                    ));
                }
            }
            CastAddonKindBlueprint::Entwine { mode_ids } => {
                if mode_ids[0] == mode_ids[1] {
                    return Err(lower_err("entwine requires two distinct mode_ids"));
                }
                if bp.base_addon_mana.is_none() || bp.repeatable {
                    return Err(lower_err(
                        "entwine requires base_addon_mana and repeatable == false",
                    ));
                }
            }
            CastAddonKindBlueprint::PairedKicker { secondary_mana } => {
                let primary = bp.base_addon_mana.ok_or_else(|| {
                    lower_err("paired_kicker requires base_addon_mana as primary cost")
                })?;
                if !is_nonzero_mana(primary) || !is_nonzero_mana(*secondary_mana) {
                    return Err(lower_err(
                        "paired_kicker primary and secondary mana costs must be nonzero",
                    ));
                }
            }
            CastAddonKindBlueprint::Spree { mode_costs } => {
                if !(2..=3).contains(&mode_costs.len()) {
                    return Err(lower_err("spree requires 2 or 3 mode_costs entries"));
                }
                if bp.repeatable {
                    return Err(lower_err("spree is non-repeatable"));
                }
            }
            CastAddonKindBlueprint::Replicate { .. } => {
                if !bp.repeatable || bp.base_addon_mana.is_none() {
                    return Err(lower_err(
                        "replicate requires repeatable == true and base_addon_mana",
                    ));
                }
            }
            CastAddonKindBlueprint::Casualty { minimum_power } => {
                if *minimum_power == 0 || bp.repeatable {
                    return Err(lower_err(
                        "casualty requires minimum_power >= 1 and repeatable == false",
                    ));
                }
            }
            CastAddonKindBlueprint::AlternativeAdditional { branch_count } => {
                if *branch_count != 2 || bp.repeatable {
                    return Err(lower_err(
                        "alternative_additional requires branch_count == 2 and repeatable == false",
                    ));
                }
            }
        }
    }
    if let Some(modifier) = &bp.modifier {
        match modifier {
            CastCostModifierKindBlueprint::FlatGenericDelta { delta }
            | CastCostModifierKindBlueprint::TargetedGenericDelta { delta, .. } => {
                if *delta == 0 {
                    return Err(lower_err("cast cost generic delta must be nonzero"));
                }
            }
            CastCostModifierKindBlueprint::DistinctTargetGenericDelta { per_target_delta } => {
                if *per_target_delta == 0 {
                    return Err(lower_err("distinct target generic delta must be nonzero"));
                }
            }
            CastCostModifierKindBlueprint::LifeSurcharge { amount } => {
                if *amount == 0 || *amount > i32::MAX as u32 {
                    return Err(lower_err(
                        "cast cost life surcharge must be in 1..=i32::MAX",
                    ));
                }
            }
            CastCostModifierKindBlueprint::PartialManaReduction { reduction } => {
                if !is_nonzero_mana(*reduction) {
                    return Err(lower_err("partial mana reduction must be nonzero"));
                }
            }
        }
    }
    Ok(())
}

/// Deterministic total-cost calculator combining base mana, repeatable addons,
/// spree mode costs, and generic/colored reductions without silent underflow.
pub fn compute_cast_cost_total(
    bp: &CastCostBlueprint,
    base: ManaCost,
    repetitions: u16,
    selected_modes: &[ModeId],
) -> Result<ManaCost, Error> {
    validate_cast_cost_blueprint(bp)
        .map_err(|e| wire_err(ErrorCode::InvalidArtifact, e.message))?;
    if !bp.repeatable && repetitions > 1 {
        return Err(wire_err(
            ErrorCode::InvalidSelection,
            "non-repeatable cast addon cannot exceed 1 repetition",
        ));
    }
    if let Some(max_rep) = bp.max_repetitions {
        if repetitions > max_rep {
            return Err(wire_err(
                ErrorCode::InvalidSelection,
                "cast addon repetitions exceed authored max_repetitions",
            ));
        }
    }
    let mut total = base;
    if let Some(addon_mana) = bp.base_addon_mana {
        if repetitions > 0 {
            let scaled = checked_mana_cost_mul(addon_mana, repetitions)?;
            total = checked_mana_cost_add(total, scaled)?;
        }
    }
    if let Some(CastAddonKindBlueprint::Spree { mode_costs }) = &bp.addon {
        if selected_modes.is_empty() {
            return Err(wire_err(
                ErrorCode::InvalidSelection,
                "spree spell must select at least one mode",
            ));
        }
        let mut seen = BTreeSet::new();
        for mode_id in selected_modes {
            if !seen.insert(*mode_id) {
                return Err(wire_err(
                    ErrorCode::InvalidSelection,
                    "duplicate spree mode selected",
                ));
            }
            let price = mode_costs.get(mode_id).ok_or_else(|| {
                wire_err(ErrorCode::InvalidSelection, "unknown spree mode id")
            })?;
            total = checked_mana_cost_add(total, *price)?;
        }
    }
    if let Some(modifier) = &bp.modifier {
        match *modifier {
            CastCostModifierKindBlueprint::FlatGenericDelta { delta }
            | CastCostModifierKindBlueprint::TargetedGenericDelta { delta, .. } => {
                if delta >= 0 {
                    let add = u16::try_from(delta).map_err(|_| {
                        wire_err(ErrorCode::InvalidState, "generic cost increase overflow")
                    })?;
                    total.generic = total.generic.checked_add(add).ok_or_else(|| {
                        wire_err(ErrorCode::InvalidState, "generic mana total overflow")
                    })?;
                } else {
                    let sub = u16::try_from(delta.unsigned_abs()).map_err(|_| {
                        wire_err(ErrorCode::InvalidState, "generic cost reduction overflow")
                    })?;
                    total = saturating_mana_cost_sub_generic(total, sub);
                }
            }
            CastCostModifierKindBlueprint::DistinctTargetGenericDelta { per_target_delta } => {
                let target_count = i32::try_from(selected_modes.len()).map_err(|_| {
                    wire_err(ErrorCode::InvalidState, "target count overflow")
                })?;
                let delta = per_target_delta.checked_mul(target_count).ok_or_else(|| {
                    wire_err(ErrorCode::InvalidState, "per-target cost delta overflow")
                })?;
                if delta >= 0 {
                    let add = u16::try_from(delta).map_err(|_| {
                        wire_err(ErrorCode::InvalidState, "generic cost increase overflow")
                    })?;
                    total.generic = total.generic.checked_add(add).ok_or_else(|| {
                        wire_err(ErrorCode::InvalidState, "generic mana total overflow")
                    })?;
                } else {
                    let sub = u16::try_from(delta.unsigned_abs()).map_err(|_| {
                        wire_err(ErrorCode::InvalidState, "generic cost reduction overflow")
                    })?;
                    total = saturating_mana_cost_sub_generic(total, sub);
                }
            }
            CastCostModifierKindBlueprint::PartialManaReduction { reduction } => {
                total = saturating_mana_cost_sub_generic(total, reduction.generic);
                for (slot, sub) in total.colored.iter_mut().zip(reduction.colored) {
                    *slot = slot.saturating_sub(sub);
                }
            }
            CastCostModifierKindBlueprint::LifeSurcharge { .. } => {}
        }
    }
    let _ = checked_mana_cost_value(total)?;
    Ok(total)
}

/// Rollback invariant: after cancelling a partially-paid spell cast, life and
/// every departed object must match the pre-cast snapshot exactly and no
/// duplicate cost slot may remain committed.
pub fn check_cast_cost_rollback_invariant(
    plan: &CastCostPaymentPlan,
    committed_mana: ManaCost,
    post_rollback_life: u32,
    pre_cast_life: u32,
    restored_objects: &[ObjectRef],
) -> Result<(), Error> {
    let mut seen_slots = BTreeSet::new();
    for slot in &plan.committed_slots {
        if !seen_slots.insert(*slot) {
            return Err(wire_err(
                ErrorCode::InvalidState,
                "duplicate CostSlotId in cast payment plan",
            ));
        }
    }
    let mut expected_departed = plan.departed_objects.clone();
    expected_departed.sort();
    let mut actual_restored = restored_objects.to_vec();
    actual_restored.sort();
    if expected_departed != actual_restored {
        return Err(wire_err(
            ErrorCode::InvalidState,
            "cast rollback failed to restore exact departed objects",
        ));
    }
    if post_rollback_life != pre_cast_life {
        return Err(wire_err(
            ErrorCode::InvalidState,
            "cast rollback failed to restore pre-cast life total",
        ));
    }
    let expected_unmodified = checked_mana_cost_add(plan.base_mana, plan.addon_mana)?;
    let _ = checked_mana_cost_value(expected_unmodified)?;
    let _ = checked_mana_cost_value(committed_mana)?;
    Ok(())
}

// ---------------------------------------------------------------------------
// 2. `scalar_effect_amount` origins (120)
// ---------------------------------------------------------------------------

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(tag = "origin", rename_all = "snake_case", deny_unknown_fields)]
pub enum ScalarOriginBlueprint {
    CommittedEventAmount,
    TargetCharacteristic {
        characteristic: PaidObjectCharacteristic,
    },
    EventObjectCharacteristic {
        characteristic: PaidObjectCharacteristic,
        read: ObjectRead,
    },
    CastManaColorCount,
    TargetPlayerHandCount,
    ControllerCommanderCastCount,
    TargetCreaturePower,
    ControllerSpeed,
    TargetGraveyardManaValue,
    SourceCounterKindCount,
    SourceTotalCounterCount,
    TargetOpponentHandExcess,
}

impl ScalarOriginBlueprint {
    pub const fn allows_binding_id(self) -> bool {
        matches!(
            self,
            Self::EventObjectCharacteristic { .. } | Self::ControllerSpeed
        )
    }

    pub const fn requires_target_slot(self) -> bool {
        matches!(
            self,
            Self::TargetCharacteristic { .. }
                | Self::TargetPlayerHandCount
                | Self::TargetCreaturePower
                | Self::TargetGraveyardManaValue
                | Self::TargetOpponentHandExcess
        )
    }

    pub const fn reads_hidden_hand_size(self) -> bool {
        matches!(
            self,
            Self::TargetPlayerHandCount | Self::TargetOpponentHandExcess
        )
    }
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct ScalarAmountBlueprint {
    pub schema_version: u16,
    pub origin: ScalarOriginBlueprint,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub binding_id: Option<String>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub arithmetic: Option<AmountArithmetic>,
    pub departure_snapshot_required: bool,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub target_slot: Option<u8>,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct ScalarEvalContextBlueprint {
    pub actor: SeatId,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub target_player: Option<SeatId>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub event_amount: Option<i32>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub captured_characteristic: Option<i32>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub distinct_mana_colors: Option<u8>,
    #[serde(default, skip_serializing_if = "BTreeMap::is_empty")]
    pub hand_counts: BTreeMap<SeatId, usize>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub commander_casts: Option<u32>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub controller_speed: Option<u8>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub source_counter_kinds: Option<u32>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub source_total_counters: Option<u32>,
    pub exposes_card_identities: bool,
}

pub fn validate_scalar_amount_blueprint(bp: &ScalarAmountBlueprint) -> LoweringResult<()> {
    require_v6(bp.schema_version, "scalar_amount_blueprint")?;
    if let ScalarOriginBlueprint::EventObjectCharacteristic { read, .. } = bp.origin {
        if read != ObjectRead::CurrentOrDeparture {
            return Err(lower_err(
                "event_object_characteristic must read CurrentOrDeparture",
            ));
        }
        if !bp.departure_snapshot_required {
            return Err(lower_err(
                "event_object_characteristic requires departure_snapshot_required == true",
            ));
        }
    }
    if let Some(binding) = &bp.binding_id {
        if !bp.origin.allows_binding_id() {
            return Err(lower_err(
                "scalar_amount_blueprint binding_id is forbidden for this origin",
            ));
        }
        if !is_valid_ident(binding) {
            return Err(lower_err("scalar_amount_blueprint binding_id is invalid"));
        }
    }
    if bp.origin.requires_target_slot() != bp.target_slot.is_some() {
        return Err(lower_err(
            "scalar_amount_blueprint target_slot presence must match origin.requires_target_slot()",
        ));
    }
    if let Some(arith) = bp.arithmetic {
        if arith.is_identity() {
            return Err(lower_err(
                "scalar_amount_blueprint arithmetic must be omitted when identity",
            ));
        }
        arith
            .validate()
            .map_err(|e| lower_err(format!("invalid scalar arithmetic: {}", e.detail)))?;
    }
    Ok(())
}

pub fn check_scalar_privacy_invariant(
    bp: &ScalarAmountBlueprint,
    ctx: &ScalarEvalContextBlueprint,
) -> Result<(), Error> {
    if ctx.exposes_card_identities {
        return Err(wire_err(
            ErrorCode::ForeignPilot,
            "scalar effect amount evaluation must never expose hidden card identities",
        ));
    }
    if bp.origin == ScalarOriginBlueprint::TargetOpponentHandExcess {
        let target = ctx.target_player.ok_or_else(|| {
            wire_err(ErrorCode::InvalidState, "missing target_player for hand excess")
        })?;
        if target == ctx.actor {
            return Err(wire_err(
                ErrorCode::InvalidSelection,
                "target_opponent_hand_excess requires target_player != actor",
            ));
        }
    }
    Ok(())
}

pub fn evaluate_scalar_amount_blueprint(
    bp: &ScalarAmountBlueprint,
    ctx: &ScalarEvalContextBlueprint,
) -> Result<i32, Error> {
    validate_scalar_amount_blueprint(bp)
        .map_err(|e| wire_err(ErrorCode::InvalidArtifact, e.message))?;
    check_scalar_privacy_invariant(bp, ctx)?;
    let raw = match bp.origin {
        ScalarOriginBlueprint::CommittedEventAmount => ctx.event_amount.ok_or_else(|| {
            wire_err(ErrorCode::InvalidState, "missing committed event amount")
        })?,
        ScalarOriginBlueprint::TargetCharacteristic { .. }
        | ScalarOriginBlueprint::EventObjectCharacteristic { .. }
        | ScalarOriginBlueprint::TargetCreaturePower
        | ScalarOriginBlueprint::TargetGraveyardManaValue => {
            ctx.captured_characteristic.ok_or_else(|| {
                wire_err(ErrorCode::InvalidState, "missing captured characteristic")
            })?
        }
        ScalarOriginBlueprint::CastManaColorCount => {
            let count = ctx.distinct_mana_colors.ok_or_else(|| {
                wire_err(ErrorCode::InvalidState, "missing distinct_mana_colors")
            })?;
            if count > MAX_MANA_COLOR_COUNT {
                return Err(wire_err(
                    ErrorCode::InvalidState,
                    "distinct_mana_colors exceeds 5 WUBRG colors",
                ));
            }
            i32::from(count)
        }
        ScalarOriginBlueprint::TargetPlayerHandCount => {
            let target = ctx.target_player.ok_or_else(|| {
                wire_err(ErrorCode::InvalidState, "missing target_player for hand count")
            })?;
            let count = ctx.hand_counts.get(&target).copied().ok_or_else(|| {
                wire_err(ErrorCode::InvalidState, "missing target hand count snapshot")
            })?;
            i32::try_from(count)
                .map_err(|_| wire_err(ErrorCode::InvalidState, "hand count exceeds i32"))?
        }
        ScalarOriginBlueprint::TargetOpponentHandExcess => {
            let target = ctx.target_player.ok_or_else(|| {
                wire_err(ErrorCode::InvalidState, "missing target opponent")
            })?;
            let opp_count = ctx.hand_counts.get(&target).copied().ok_or_else(|| {
                wire_err(ErrorCode::InvalidState, "missing opponent hand count snapshot")
            })?;
            let actor_count = ctx.hand_counts.get(&ctx.actor).copied().ok_or_else(|| {
                wire_err(ErrorCode::InvalidState, "missing actor hand count snapshot")
            })?;
            let excess = opp_count.saturating_sub(actor_count);
            i32::try_from(excess)
                .map_err(|_| wire_err(ErrorCode::InvalidState, "hand excess exceeds i32"))?
        }
        ScalarOriginBlueprint::ControllerCommanderCastCount => {
            let casts = ctx.commander_casts.ok_or_else(|| {
                wire_err(ErrorCode::InvalidState, "missing commander cast count")
            })?;
            i32::try_from(casts)
                .map_err(|_| wire_err(ErrorCode::InvalidState, "commander casts exceed i32"))?
        }
        ScalarOriginBlueprint::ControllerSpeed => {
            let speed = ctx.controller_speed.ok_or_else(|| {
                wire_err(ErrorCode::InvalidState, "missing controller speed")
            })?;
            if speed > MAX_AETHERDRIFT_SPEED {
                return Err(wire_err(
                    ErrorCode::InvalidState,
                    "controller speed exceeds max speed 4",
                ));
            }
            i32::from(speed)
        }
        ScalarOriginBlueprint::SourceCounterKindCount => {
            let kinds = ctx.source_counter_kinds.ok_or_else(|| {
                wire_err(ErrorCode::InvalidState, "missing source counter kind count")
            })?;
            i32::try_from(kinds)
                .map_err(|_| wire_err(ErrorCode::InvalidState, "counter kinds exceed i32"))?
        }
        ScalarOriginBlueprint::SourceTotalCounterCount => {
            let total = ctx.source_total_counters.ok_or_else(|| {
                wire_err(ErrorCode::InvalidState, "missing source total counter count")
            })?;
            i32::try_from(total)
                .map_err(|_| wire_err(ErrorCode::InvalidState, "total counters exceed i32"))?
        }
    };
    match bp.arithmetic {
        Some(arith) => arith.apply(raw),
        None => Ok(raw),
    }
}

// ---------------------------------------------------------------------------
// 3. `public condition` envelopes (88)
// ---------------------------------------------------------------------------

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum PubCondComparisonBlueprint {
    AtLeast,
    AtMost,
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum PubCondReductionBlueprint {
    Sum,
    DistinctCount,
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum PubCondKindBlueprint {
    ControllerCreatureNumericExists {
        characteristic: EffectiveStat,
        comparison: PubCondComparisonBlueprint,
        threshold: i32,
        exclude_source: bool,
    },
    PublicPowerAggregateAtLeast {
        characteristic: EffectiveStat,
        reduction: PubCondReductionBlueprint,
        minimum: i32,
        source_controller_only: bool,
    },
    ControllerMaxSpeed {
        max_speed: u8,
    },
    PermanentColorIsMostCommon {
        color: ManaColor,
        allow_tie: bool,
    },
    ControllerMoreLifeThanOpponent,
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct PubCondBlueprint {
    pub schema_version: u16,
    pub envelope_version: u32,
    pub condition: PubCondKindBlueprint,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct PubCondSnapshotBlueprint {
    pub controller: SeatId,
    pub controller_life: i32,
    pub opponent_lives: BTreeMap<SeatId, i32>,
    pub controller_speed: u8,
    /// `(object_ref, power, toughness)` for controller's battlefield creatures.
    pub controller_creatures: Vec<(ObjectRef, i32, i32)>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub source_object: Option<ObjectRef>,
    /// Counts for W, U, B, R, G permanents on the battlefield.
    pub battlefield_color_counts: [u32; 5],
}

pub fn validate_pub_cond_blueprint(bp: &PubCondBlueprint) -> LoweringResult<()> {
    require_v6(bp.schema_version, "pub_cond_blueprint")?;
    match bp.condition {
        PubCondKindBlueprint::ControllerCreatureNumericExists { threshold, .. } => {
            if bp.envelope_version != 5 {
                return Err(lower_err(
                    "controller_creature_numeric_exists requires envelope_version == 5",
                ));
            }
            if threshold < 0 {
                return Err(lower_err(
                    "controller_creature_numeric_exists threshold must be non-negative",
                ));
            }
        }
        PubCondKindBlueprint::PublicPowerAggregateAtLeast {
            minimum,
            source_controller_only,
            ..
        } => {
            if bp.envelope_version != 9 {
                return Err(lower_err(
                    "public_power_aggregate_at_least requires envelope_version == 9",
                ));
            }
            if minimum < 1 || !source_controller_only {
                return Err(lower_err(
                    "public_power_aggregate_at_least requires minimum >= 1 and source_controller_only == true",
                ));
            }
        }
        PubCondKindBlueprint::ControllerMaxSpeed { max_speed } => {
            if bp.envelope_version != 1 || max_speed != MAX_AETHERDRIFT_SPEED {
                return Err(lower_err(
                    "controller_max_speed requires envelope_version == 1 and max_speed == 4",
                ));
            }
        }
        PubCondKindBlueprint::PermanentColorIsMostCommon { color, .. } => {
            if bp.envelope_version != 7 {
                return Err(lower_err(
                    "permanent_color_is_most_common requires envelope_version == 7",
                ));
            }
            if color == ManaColor::Colorless {
                return Err(lower_err(
                    "permanent_color_is_most_common requires a W/U/B/R/G color",
                ));
            }
        }
        PubCondKindBlueprint::ControllerMoreLifeThanOpponent => {
            if bp.envelope_version != 1 {
                return Err(lower_err(
                    "controller_more_life_than_opponent requires envelope_version == 1",
                ));
            }
        }
    }
    Ok(())
}

pub fn evaluate_pub_cond_blueprint(
    bp: &PubCondBlueprint,
    snap: &PubCondSnapshotBlueprint,
) -> Result<bool, Error> {
    validate_pub_cond_blueprint(bp)
        .map_err(|e| wire_err(ErrorCode::InvalidArtifact, e.message))?;
    if snap.opponent_lives.contains_key(&snap.controller) {
        return Err(wire_err(
            ErrorCode::InvalidState,
            "opponent_lives must not include controller seat",
        ));
    }
    if snap.controller_speed > MAX_AETHERDRIFT_SPEED {
        return Err(wire_err(
            ErrorCode::InvalidState,
            "controller_speed exceeds max speed 4",
        ));
    }
    match bp.condition {
        PubCondKindBlueprint::ControllerCreatureNumericExists {
            characteristic,
            comparison,
            threshold,
            exclude_source,
        } => Ok(snap.controller_creatures.iter().any(|&(obj, power, tough)| {
            if exclude_source && snap.source_object == Some(obj) {
                return false;
            }
            let val = match characteristic {
                EffectiveStat::Power => power,
                EffectiveStat::Toughness => tough,
            };
            match comparison {
                PubCondComparisonBlueprint::AtLeast => val >= threshold,
                PubCondComparisonBlueprint::AtMost => val <= threshold,
            }
        })),
        PubCondKindBlueprint::PublicPowerAggregateAtLeast {
            characteristic,
            reduction,
            minimum,
            ..
        } => {
            let mut values = snap.controller_creatures.iter().map(|&(_, power, tough)| {
                match characteristic {
                    EffectiveStat::Power => power,
                    EffectiveStat::Toughness => tough,
                }
            });
            let total = match reduction {
                PubCondReductionBlueprint::Sum => values.try_fold(0i32, |acc, v| {
                    acc.checked_add(v).ok_or_else(|| {
                        wire_err(ErrorCode::InvalidState, "public aggregate sum overflow")
                    })
                })?,
                PubCondReductionBlueprint::DistinctCount => {
                    let set: BTreeSet<i32> = values.collect();
                    i32::try_from(set.len()).map_err(|_| {
                        wire_err(ErrorCode::InvalidState, "distinct count overflow")
                    })?
                }
            };
            Ok(total >= minimum)
        }
        PubCondKindBlueprint::ControllerMaxSpeed { max_speed } => {
            Ok(snap.controller_speed >= max_speed)
        }
        PubCondKindBlueprint::PermanentColorIsMostCommon { color, allow_tie } => {
            let idx = color.index();
            let count = snap.battlefield_color_counts[idx];
            if count == 0 {
                return Ok(false);
            }
            Ok(snap
                .battlefield_color_counts
                .iter()
                .enumerate()
                .all(|(other_idx, &other_count)| {
                    if other_idx == idx {
                        true
                    } else if allow_tie {
                        count >= other_count
                    } else {
                        count > other_count
                    }
                }))
        }
        PubCondKindBlueprint::ControllerMoreLifeThanOpponent => Ok(snap
            .opponent_lives
            .values()
            .any(|&opp_life| snap.controller_life > opp_life)),
    }
}

/// Determinism check: permuting creature order must produce the exact same
/// boolean decision under public-condition evaluation.
pub fn check_pub_cond_determinism_invariant(
    bp: &PubCondBlueprint,
    lhs: &PubCondSnapshotBlueprint,
    rhs: &PubCondSnapshotBlueprint,
) -> Result<(), Error> {
    let left_val = evaluate_pub_cond_blueprint(bp, lhs)?;
    let right_val = evaluate_pub_cond_blueprint(bp, rhs)?;
    if left_val != right_val {
        return Err(wire_err(
            ErrorCode::InvalidState,
            "public condition evaluation is not order-invariant",
        ));
    }
    Ok(())
}

// ---------------------------------------------------------------------------
// 4. `choose_cards_apnap` players (78)
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum ApnapPlayersBlueprint {
    ContextTarget,
    ContextDefendingPlayer,
    ContextPlayer,
    ContextPreviousController,
    ContextController,
    Controller,
    OtherPlayers,
    AnnouncedTargets,
    TargetCurrentController { slot: u8 },
    TargetGroupMember { group_id: String, slot: u8 },
    TargetControllerInfo { slot: u8 },
    TargetOwnerInfo { slot: u8 },
    LandCountMaximizers,
}

impl ApnapPlayersBlueprint {
    pub const fn requires_target_binding(&self) -> bool {
        matches!(
            self,
            Self::AnnouncedTargets
                | Self::TargetCurrentController { .. }
                | Self::TargetGroupMember { .. }
                | Self::TargetControllerInfo { .. }
                | Self::TargetOwnerInfo { .. }
        )
    }
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum ApnapCountBlueprint {
    Fixed { value: u16 },
    ContextAmount,
    PublicQueryCount { coefficient: i32 },
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct ApnapBlueprint {
    pub schema_version: u16,
    pub players: ApnapPlayersBlueprint,
    pub zone: ApnapZone,
    pub action: ApnapAction,
    pub count: ApnapCountBlueprint,
    pub hidden: bool,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub target_ref: Option<String>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub prompt: Option<String>,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct ApnapSeatOrderReceipt {
    pub active_seat: SeatId,
    pub turn_order: Vec<SeatId>,
    pub resolved_participants: Vec<SeatId>,
    pub submitted_by_seat: BTreeMap<SeatId, Vec<ObjectRef>>,
    pub revealed_publicly: bool,
}

pub fn validate_apnap_blueprint(bp: &ApnapBlueprint) -> LoweringResult<()> {
    require_v6(bp.schema_version, "apnap_blueprint")?;
    if let ApnapPlayersBlueprint::TargetGroupMember { group_id, .. } = &bp.players {
        if !is_valid_ident(group_id) {
            return Err(lower_err("apnap_blueprint target group_id is invalid"));
        }
    }
    match bp.count {
        ApnapCountBlueprint::Fixed { value } if value == 0 => {
            return Err(lower_err("apnap_blueprint fixed count must be >= 1"));
        }
        ApnapCountBlueprint::PublicQueryCount { coefficient } if coefficient <= 0 => {
            return Err(lower_err(
                "apnap_blueprint public query coefficient must be positive",
            ));
        }
        _ => {}
    }
    if bp.hidden && bp.zone != ApnapZone::Hand {
        return Err(lower_err(
            "apnap_blueprint hidden selection is restricted to hand zone",
        ));
    }
    match (bp.zone, bp.action) {
        (ApnapZone::Hand, ApnapAction::Discard)
        | (ApnapZone::Battlefield, ApnapAction::Sacrifice)
        | (_, ApnapAction::Exile) => {}
        (ApnapZone::Hand, ApnapAction::ReturnToHand) => {
            return Err(lower_err(
                "apnap_blueprint return_to_hand cannot select from hand",
            ));
        }
        (_, ApnapAction::Discard) => {
            return Err(lower_err("apnap_blueprint discard requires hand zone"));
        }
        (_, ApnapAction::Sacrifice) => {
            return Err(lower_err(
                "apnap_blueprint sacrifice requires battlefield zone",
            ));
        }
        (_, ApnapAction::ReturnToHand) => {}
    }
    if !bp.players.requires_target_binding() && bp.target_ref.is_some() {
        return Err(lower_err(
            "apnap_blueprint unexpected target_ref on untargeted selector",
        ));
    }
    Ok(())
}

/// Deterministic APNAP seat order rotation starting at `active_seat` (CR 101.4).
pub fn resolve_apnap_order(
    active_seat: SeatId,
    turn_order: &[SeatId],
    participants: &BTreeSet<SeatId>,
) -> Result<Vec<SeatId>, Error> {
    if turn_order.is_empty() {
        return Err(wire_err(ErrorCode::InvalidState, "turn_order cannot be empty"));
    }
    let start_idx = turn_order
        .iter()
        .position(|&s| s == active_seat)
        .ok_or_else(|| {
            wire_err(ErrorCode::InvalidState, "active_seat missing from turn_order")
        })?;
    let mut seen = BTreeSet::new();
    for &seat in turn_order {
        if !seen.insert(seat) {
            return Err(wire_err(
                ErrorCode::InvalidState,
                "duplicate seat in turn_order",
            ));
        }
    }
    let mut ordered = Vec::with_capacity(participants.len());
    for offset in 0..turn_order.len() {
        let seat = turn_order[(start_idx + offset) % turn_order.len()];
        if participants.contains(&seat) {
            ordered.push(seat);
        }
    }
    Ok(ordered)
}

pub fn check_apnap_privacy_and_determinism(
    bp: &ApnapBlueprint,
    receipt: &ApnapSeatOrderReceipt,
    viewer: SeatId,
) -> Result<(), Error> {
    validate_apnap_blueprint(bp)
        .map_err(|e| wire_err(ErrorCode::InvalidArtifact, e.message))?;
    let participant_set: BTreeSet<SeatId> = receipt.resolved_participants.iter().copied().collect();
    let expected_order =
        resolve_apnap_order(receipt.active_seat, &receipt.turn_order, &participant_set)?;
    if receipt.resolved_participants != expected_order {
        return Err(wire_err(
            ErrorCode::InvalidState,
            "APNAP receipt participants do not follow deterministic APNAP order",
        ));
    }
    if bp.hidden && receipt.revealed_publicly {
        return Err(wire_err(
            ErrorCode::ForeignPilot,
            "hidden APNAP hand selection must not reveal pending choices publicly",
        ));
    }
    if bp.hidden {
        for &seat in receipt.submitted_by_seat.keys() {
            if seat != viewer {
                return Err(wire_err(
                    ErrorCode::ForeignPilot,
                    "viewer cannot inspect another seat's hidden APNAP selection",
                ));
            }
        }
    }
    let mut seen_objects = BTreeSet::new();
    for cards in receipt.submitted_by_seat.values() {
        for &obj in cards {
            if !seen_objects.insert(obj) {
                return Err(wire_err(
                    ErrorCode::InvalidState,
                    "duplicate ObjectRef across APNAP selections",
                ));
            }
        }
    }
    Ok(())
}

// ---------------------------------------------------------------------------
// 5. `fixed_hand_inspection` (71)
// ---------------------------------------------------------------------------

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum HandInspectionModeBlueprint {
    Reveal,
    Look,
    RevealSelectedThree,
}

impl HandInspectionModeBlueprint {
    pub const fn is_public(self) -> bool {
        matches!(self, Self::Reveal | Self::RevealSelectedThree)
    }
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum HandInspectionActionBlueprint {
    Discard,
    Observe,
    Exile,
    DiscardAll,
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum HandInspectionBindingBlueprint {
    Controller,
    TargetSlot { slot: u8 },
    TargetGroupClause { clause: u8, slot: u8 },
    DefendingPlayer,
}

#[derive(Clone, Debug, Default, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct HandInspectionFilterBlueprint {
    pub types_all: Vec<CardType>,
    pub types_any: Vec<CardType>,
    pub excluded_types: Vec<CardType>,
    pub subtypes_all: Vec<String>,
    pub subtypes_any: Vec<String>,
    pub excluded_subtypes: Vec<String>,
    pub supertypes_all: Vec<String>,
    pub excluded_supertypes: Vec<String>,
    pub colors_all: Vec<ManaColor>,
    pub colors_any: Vec<ManaColor>,
    pub keywords_all: Vec<String>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub colorless: Option<bool>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub mana_value_min: Option<u32>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub mana_value_max: Option<u32>,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct HandInspectionBlueprint {
    pub schema_version: u16,
    pub visibility: HandInspectionModeBlueprint,
    pub action: HandInspectionActionBlueprint,
    pub player: HandInspectionBindingBlueprint,
    pub target: HandInspectionBindingBlueprint,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub filter: Option<HandInspectionFilterBlueprint>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub optional_owner_play_tax: Option<u32>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub defending_hand_observation_version: Option<u32>,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct HandInspectionVisibilityReceipt {
    pub target_owner: SeatId,
    pub authorized_viewer: SeatId,
    pub public: bool,
    pub exposed_cards: Vec<ObjectRef>,
    pub chosen_cards: Vec<ObjectRef>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub exile_linked_source: Option<ObjectRef>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub play_tax_applied: Option<u32>,
}

pub fn validate_hand_inspection_blueprint(bp: &HandInspectionBlueprint) -> LoweringResult<()> {
    require_v6(bp.schema_version, "hand_inspection_blueprint")?;
    let needs_filter = !matches!(bp.action, HandInspectionActionBlueprint::Observe);
    if needs_filter != bp.filter.is_some() {
        return Err(lower_err(
            "hand_inspection_blueprint filter presence must match action != Observe",
        ));
    }
    if let Some(filter) = &bp.filter {
        if let (Some(min), Some(max)) = (filter.mana_value_min, filter.mana_value_max) {
            if min > max {
                return Err(lower_err(
                    "hand_inspection_blueprint mana_value_min exceeds mana_value_max",
                ));
            }
        }
        if filter.colors_all.contains(&ManaColor::Colorless)
            || filter.colors_any.contains(&ManaColor::Colorless)
        {
            return Err(lower_err(
                "hand_inspection_blueprint color lists cannot contain colorless (use `colorless`)",
            ));
        }
    }
    match bp.visibility {
        HandInspectionModeBlueprint::RevealSelectedThree => {
            if bp.action != HandInspectionActionBlueprint::Discard
                || bp.player != (HandInspectionBindingBlueprint::TargetSlot { slot: 0 })
                || bp.target != (HandInspectionBindingBlueprint::TargetSlot { slot: 0 })
            {
                return Err(lower_err(
                    "reveal_selected_three requires Discard and player=target=TargetSlot(0)",
                ));
            }
        }
        HandInspectionModeBlueprint::Reveal | HandInspectionModeBlueprint::Look => {
            if bp.player != HandInspectionBindingBlueprint::Controller {
                return Err(lower_err(
                    "reveal/look hand inspection requires player == Controller",
                ));
            }
        }
    }
    if bp.action == HandInspectionActionBlueprint::DiscardAll
        && bp.visibility != HandInspectionModeBlueprint::Reveal
    {
        return Err(lower_err(
            "discard_all hand inspection requires visibility == Reveal",
        ));
    }
    if let Some(tax) = bp.optional_owner_play_tax {
        if tax == 0
            || bp.visibility != HandInspectionModeBlueprint::Look
            || bp.action != HandInspectionActionBlueprint::Exile
        {
            return Err(lower_err(
                "optional_owner_play_tax requires positive tax with Look + Exile",
            ));
        }
    }
    match bp.defending_hand_observation_version {
        Some(1) => {
            if bp.visibility != HandInspectionModeBlueprint::Look
                || bp.action != HandInspectionActionBlueprint::Observe
                || bp.target != HandInspectionBindingBlueprint::DefendingPlayer
            {
                return Err(lower_err(
                    "defending_hand_observation_version == 1 requires Look + Observe + DefendingPlayer",
                ));
            }
        }
        Some(_) => {
            return Err(lower_err(
                "unsupported defending_hand_observation_version (expected 1)",
            ));
        }
        None if bp.target == HandInspectionBindingBlueprint::DefendingPlayer => {
            return Err(lower_err(
                "DefendingPlayer target requires defending_hand_observation_version == 1",
            ));
        }
        None => {}
    }
    Ok(())
}

pub fn check_hand_inspection_privacy_invariant(
    bp: &HandInspectionBlueprint,
    receipt: &HandInspectionVisibilityReceipt,
    viewer: SeatId,
) -> Result<(), Error> {
    validate_hand_inspection_blueprint(bp)
        .map_err(|e| wire_err(ErrorCode::InvalidArtifact, e.message))?;
    if receipt.public != bp.visibility.is_public() {
        return Err(wire_err(
            ErrorCode::InvalidState,
            "hand inspection receipt visibility disagrees with blueprint",
        ));
    }
    if !receipt.public && viewer != receipt.authorized_viewer && viewer != receipt.target_owner {
        return Err(wire_err(
            ErrorCode::ForeignPilot,
            "private hand inspection belongs to another pilot",
        ));
    }
    if bp.visibility == HandInspectionModeBlueprint::RevealSelectedThree
        && receipt.exposed_cards.len() > REVEAL_SELECTED_THREE_LIMIT
    {
        return Err(wire_err(
            ErrorCode::InvalidSelection,
            "reveal_selected_three cannot expose more than 3 cards",
        ));
    }
    if receipt.play_tax_applied != bp.optional_owner_play_tax {
        return Err(wire_err(
            ErrorCode::InvalidState,
            "hand inspection play tax disagrees with blueprint",
        ));
    }
    if bp.optional_owner_play_tax.is_some()
        && !receipt.chosen_cards.is_empty()
        && receipt.exile_linked_source.is_none()
    {
        return Err(wire_err(
            ErrorCode::InvalidState,
            "play-tax exile requires a CR 610.3 linked source object",
        ));
    }
    Ok(())
}

pub fn check_hand_inspection_rollback_invariant(
    hand_before: &[ObjectRef],
    hand_after: &[ObjectRef],
    moved_out: &[ObjectRef],
    action: HandInspectionActionBlueprint,
) -> Result<(), Error> {
    if action == HandInspectionActionBlueprint::Observe && !moved_out.is_empty() {
        return Err(wire_err(
            ErrorCode::InvalidState,
            "observe hand inspection must not move any cards",
        ));
    }
    let mut before = hand_before.to_vec();
    before.sort();
    let mut after_plus_moved = Vec::with_capacity(hand_after.len() + moved_out.len());
    after_plus_moved.extend_from_slice(hand_after);
    after_plus_moved.extend_from_slice(moved_out);
    after_plus_moved.sort();
    if before != after_plus_moved {
        return Err(wire_err(
            ErrorCode::InvalidState,
            "hand inspection violated card conservation across hand and destination zone",
        ));
    }
    Ok(())
}

// ---------------------------------------------------------------------------
// 6. `other-zone activation` graveyard return (66)
// ---------------------------------------------------------------------------

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum GraveyardReturnDestBlueprint {
    Hand,
    Battlefield,
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum GraveyardReturnTimingBlueprint {
    Instant,
    Sorcery,
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct GraveyardReturnCounterBlueprint {
    pub version: u16,
    pub kind: CounterKind,
    pub amount: u32,
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum GraveyardReturnFollowupBlueprint {
    LoseOneLife,
    SkipNextTurn,
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(tag = "mode", rename_all = "snake_case", deny_unknown_fields)]
pub enum GraveyardReturnCostBlueprint {
    ManaOnly,
    NonMana {
        has_choices: bool,
        life_payment: u32,
    },
    ManaAndNonMana {
        has_choices: bool,
        life_payment: u32,
    },
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct GraveyardReturnBlueprint {
    pub schema_version: u16,
    pub move_schema_version: u16,
    pub destination: GraveyardReturnDestBlueprint,
    pub tapped: bool,
    pub timing: GraveyardReturnTimingBlueprint,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub entry_counter: Option<GraveyardReturnCounterBlueprint>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub followup: Option<GraveyardReturnFollowupBlueprint>,
    pub cost: GraveyardReturnCostBlueprint,
    pub access: ActivationAccess,
    pub mana_cost: ManaCost,
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct GraveyardReturnTransitionReceipt {
    pub owner: SeatId,
    pub actor: SeatId,
    pub source_before: ObjectRef,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub source_after: Option<ObjectRef>,
    pub from_zone: Zone,
    pub to_zone: Zone,
    pub entered_tapped: bool,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub applied_counter: Option<(CounterKind, u32)>,
    pub life_before: i32,
    pub life_after: i32,
    pub skipped_next_turn_scheduled: bool,
    pub mana_spent: ManaCost,
}

pub fn validate_graveyard_return_blueprint(bp: &GraveyardReturnBlueprint) -> LoweringResult<()> {
    require_v6(bp.schema_version, "graveyard_return_blueprint")?;
    match bp.destination {
        GraveyardReturnDestBlueprint::Hand => {
            if bp.tapped
                || bp.access != ActivationAccess::GraveyardOwner
                || bp.move_schema_version != 1
                || bp.entry_counter.is_some()
                || bp.followup.is_some()
            {
                return Err(lower_err(
                    "graveyard-to-hand return requires GraveyardOwner, move v1, untapped, no counter/followup",
                ));
            }
        }
        GraveyardReturnDestBlueprint::Battlefield => {
            if bp.access != ActivationAccess::OwnGraveyard {
                return Err(lower_err(
                    "graveyard-to-battlefield return requires ActivationAccess::OwnGraveyard",
                ));
            }
        }
    }
    match bp.move_schema_version {
        1 => {
            if bp.entry_counter.is_some() || bp.followup.is_some() {
                return Err(lower_err("move v1 forbids entry_counter and followup"));
            }
        }
        2 => {
            if bp.followup.is_none() || bp.entry_counter.is_some() {
                return Err(lower_err("move v2 requires followup and forbids entry_counter"));
            }
        }
        3 => {
            let counter = bp
                .entry_counter
                .ok_or_else(|| lower_err("move v3 requires entry_counter"))?;
            if bp.followup.is_some() || counter.amount == 0 {
                return Err(lower_err(
                    "move v3 forbids followup and requires entry_counter.amount >= 1",
                ));
            }
            match (counter.version, counter.kind) {
                (1, CounterKind::PlusOnePlusOne) | (2, CounterKind::Finality) => {}
                _ => {
                    return Err(lower_err(
                        "move v3 unsupported entry_counter version/kind pair",
                    ));
                }
            }
        }
        _ => return Err(lower_err("unsupported graveyard return move_schema_version")),
    }
    match bp.cost {
        GraveyardReturnCostBlueprint::ManaOnly => {
            if !is_nonzero_mana(bp.mana_cost) {
                return Err(lower_err("ManaOnly graveyard return requires nonzero mana"));
            }
        }
        GraveyardReturnCostBlueprint::NonMana {
            has_choices,
            life_payment,
        } => {
            if is_nonzero_mana(bp.mana_cost) || (!has_choices && life_payment == 0) {
                return Err(lower_err(
                    "NonMana graveyard return requires zero mana and choices or life_payment",
                ));
            }
        }
        GraveyardReturnCostBlueprint::ManaAndNonMana {
            has_choices,
            life_payment,
        } => {
            if !is_nonzero_mana(bp.mana_cost) || (!has_choices && life_payment == 0) {
                return Err(lower_err(
                    "ManaAndNonMana graveyard return requires nonzero mana and choices or life_payment",
                ));
            }
        }
    }
    Ok(())
}

pub fn check_graveyard_return_privacy_and_ownership(
    bp: &GraveyardReturnBlueprint,
    receipt: &GraveyardReturnTransitionReceipt,
) -> Result<(), Error> {
    validate_graveyard_return_blueprint(bp)
        .map_err(|e| wire_err(ErrorCode::InvalidArtifact, e.message))?;
    if receipt.actor != receipt.owner {
        return Err(wire_err(
            ErrorCode::ForeignPilot,
            "only the card owner may activate an owned graveyard return",
        ));
    }
    if receipt.from_zone != Zone::Graveyard {
        return Err(wire_err(
            ErrorCode::InvalidState,
            "graveyard return must originate from Zone::Graveyard",
        ));
    }
    let expected_dest = match bp.destination {
        GraveyardReturnDestBlueprint::Hand => Zone::Hand,
        GraveyardReturnDestBlueprint::Battlefield => Zone::Battlefield,
    };
    if receipt.to_zone != expected_dest {
        return Err(wire_err(
            ErrorCode::InvalidState,
            "graveyard return destination zone disagrees with blueprint",
        ));
    }
    let after = receipt.source_after.ok_or_else(|| {
        wire_err(ErrorCode::InvalidState, "committed graveyard return requires source_after")
    })?;
    if after.id != receipt.source_before.id || after.incarnation <= receipt.source_before.incarnation
    {
        return Err(wire_err(
            ErrorCode::InvalidState,
            "zone change must preserve ObjectId and increment incarnation (CR 400.7)",
        ));
    }
    if receipt.entered_tapped != bp.tapped {
        return Err(wire_err(
            ErrorCode::InvalidState,
            "graveyard return tapped state disagrees with blueprint",
        ));
    }
    let expected_counter = bp.entry_counter.map(|c| (c.kind, c.amount));
    if receipt.applied_counter != expected_counter {
        return Err(wire_err(
            ErrorCode::InvalidState,
            "graveyard return entry counter disagrees with blueprint",
        ));
    }
    match bp.followup {
        Some(GraveyardReturnFollowupBlueprint::LoseOneLife) => {
            if receipt.life_after != receipt.life_before.saturating_sub(1) {
                return Err(wire_err(
                    ErrorCode::InvalidState,
                    "lose_one_life followup must reduce controller life by 1",
                ));
            }
        }
        Some(GraveyardReturnFollowupBlueprint::SkipNextTurn) => {
            if !receipt.skipped_next_turn_scheduled {
                return Err(wire_err(
                    ErrorCode::InvalidState,
                    "skip_next_turn followup must schedule a turn skip",
                ));
            }
        }
        None => {
            if receipt.skipped_next_turn_scheduled {
                return Err(wire_err(
                    ErrorCode::InvalidState,
                    "unexpected turn skip scheduled without SkipNextTurn followup",
                ));
            }
        }
    }
    Ok(())
}

pub fn check_graveyard_return_rollback_invariant(
    bp: &GraveyardReturnBlueprint,
    pre_gy: &[ObjectRef],
    post_gy: &[ObjectRef],
    receipt: &GraveyardReturnTransitionReceipt,
    aborted: bool,
) -> Result<(), Error> {
    if aborted {
        if pre_gy != post_gy {
            return Err(wire_err(
                ErrorCode::InvalidState,
                "aborted graveyard return must leave graveyard unchanged",
            ));
        }
        if receipt.life_after != receipt.life_before || receipt.skipped_next_turn_scheduled {
            return Err(wire_err(
                ErrorCode::InvalidState,
                "aborted graveyard return must not apply life loss or turn skip",
            ));
        }
        if receipt.source_after.is_some() {
            return Err(wire_err(
                ErrorCode::InvalidState,
                "aborted graveyard return must not emit a zone-changed ObjectRef",
            ));
        }
        return Ok(());
    }
    check_graveyard_return_privacy_and_ownership(bp, receipt)?;
    if !pre_gy.contains(&receipt.source_before) || post_gy.contains(&receipt.source_before) {
        return Err(wire_err(
            ErrorCode::InvalidState,
            "committed graveyard return must remove source_before from graveyard",
        ));
    }
    Ok(())
}

// ---------------------------------------------------------------------------
// Cross-family envelope & invariant report
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(tag = "family", content = "payload", rename_all = "snake_case")]
pub enum W8RuntimeBlueprintFamily {
    CastCost(CastCostBlueprint),
    ScalarAmount(ScalarAmountBlueprint),
    PublicCondition(PubCondBlueprint),
    ApnapPlayers(ApnapBlueprint),
    FixedHandInspection(HandInspectionBlueprint),
    GraveyardReturn(GraveyardReturnBlueprint),
}

impl W8RuntimeBlueprintFamily {
    pub fn validate(&self) -> LoweringResult<()> {
        match self {
            Self::CastCost(bp) => validate_cast_cost_blueprint(bp),
            Self::ScalarAmount(bp) => validate_scalar_amount_blueprint(bp),
            Self::PublicCondition(bp) => validate_pub_cond_blueprint(bp),
            Self::ApnapPlayers(bp) => validate_apnap_blueprint(bp),
            Self::FixedHandInspection(bp) => validate_hand_inspection_blueprint(bp),
            Self::GraveyardReturn(bp) => validate_graveyard_return_blueprint(bp),
        }
    }

    pub const fn cards_est(&self) -> u32 {
        match self {
            Self::CastCost(_) => FAMILY_CAST_COST_CARDS_EST,
            Self::ScalarAmount(_) => FAMILY_SCALAR_AMOUNT_CARDS_EST,
            Self::PublicCondition(_) => FAMILY_PUB_COND_CARDS_EST,
            Self::ApnapPlayers(_) => FAMILY_APNAP_PLAYERS_CARDS_EST,
            Self::FixedHandInspection(_) => FAMILY_HAND_INSPECTION_CARDS_EST,
            Self::GraveyardReturn(_) => FAMILY_GRAVEYARD_RETURN_CARDS_EST,
        }
    }
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct W8BlueprintInvariantReport {
    pub family: String,
    pub schema_version: u16,
    pub cards_est: u32,
    pub privacy_checked: bool,
    pub determinism_checked: bool,
    pub rollback_checked: bool,
}

/// Strictly parse a version-gated blueprint envelope using the local 2-arg `has_exact_keys`.
pub fn parse_w8_blueprint_envelope(
    schema_version: u16,
    raw: &Value,
) -> LoweringResult<W8RuntimeBlueprintFamily> {
    require_v6(schema_version, "w8_rt_blueprints_b")?;
    let map = raw
        .as_object()
        .ok_or_else(|| lower_err("blueprint envelope must be a JSON object"))?;
    if !has_exact_keys(map, BLUEPRINT_ENVELOPE_KEYS) {
        return Err(lower_err(
            "blueprint envelope requires exact keys [family, payload, schema_version]",
        ));
    }
    let env_sv = map["schema_version"]
        .as_u64()
        .and_then(|v| u16::try_from(v).ok())
        .ok_or_else(|| lower_err("blueprint envelope schema_version must be a u16"))?;
    require_v6(env_sv, "w8_rt_blueprints_b.envelope")?;
    let family: W8RuntimeBlueprintFamily = serde_json::from_value(serde_json::json!({
        "family": map["family"],
        "payload": map["payload"],
    }))
    .map_err(|e| lower_err(format!("invalid blueprint envelope payload: {e}")))?;
    family.validate()?;
    Ok(family)
}

// ---------------------------------------------------------------------------
// 8 focused unit tests
// ---------------------------------------------------------------------------

#[cfg(test)]
mod tests {
    use super::*;
    use crate::game::state::ObjectId;
    use serde_json::json;

    fn obj(id: u64, incarnation: u32) -> ObjectRef {
        ObjectRef {
            id: ObjectId(id),
            incarnation,
        }
    }

    fn mana(generic: u16, colored: [u16; 6]) -> ManaCost {
        ManaCost { generic, colored }
    }

    #[test]
    fn cast_cost_blueprint_validates_totals_and_rollback() {
        let mut mode_costs = BTreeMap::new();
        mode_costs.insert(ModeId(0), mana(1, [0, 0, 1, 0, 0, 0]));
        mode_costs.insert(ModeId(1), mana(2, [0, 0, 0, 0, 0, 0]));
        let bp = CastCostBlueprint {
            schema_version: 6,
            slot: CostSlotId(0),
            addon: Some(CastAddonKindBlueprint::Spree { mode_costs }),
            base_addon_mana: None,
            modifier: Some(CastCostModifierKindBlueprint::FlatGenericDelta { delta: -1 }),
            repeatable: false,
            max_repetitions: None,
        };
        assert!(validate_cast_cost_blueprint(&bp).is_ok());
        let total = compute_cast_cost_total(
            &bp,
            mana(0, [0, 0, 1, 0, 0, 0]),
            1,
            &[ModeId(0), ModeId(1)],
        )
        .expect("spree total should compute cleanly");
        assert_eq!(total, mana(2, [0, 0, 2, 0, 0, 0]));

        let plan = CastCostPaymentPlan {
            base_mana: mana(0, [0, 0, 1, 0, 0, 0]),
            addon_mana: mana(3, [0, 0, 1, 0, 0, 0]),
            total_generic_delta: -1,
            life_paid: 2,
            committed_slots: vec![CostSlotId(0)],
            departed_objects: vec![obj(10, 1), obj(11, 1)],
            selected_modes: vec![ModeId(0), ModeId(1)],
        };
        assert!(
            check_cast_cost_rollback_invariant(
                &plan,
                total,
                40,
                40,
                &[obj(11, 1), obj(10, 1)]
            )
            .is_ok()
        );
        assert!(
            check_cast_cost_rollback_invariant(&plan, total, 38, 40, &[obj(10, 1), obj(11, 1)])
                .is_err()
        );
    }

    #[test]
    fn scalar_amount_blueprint_validates_evaluates_and_enforces_privacy() {
        let bp = ScalarAmountBlueprint {
            schema_version: 6,
            origin: ScalarOriginBlueprint::TargetOpponentHandExcess,
            binding_id: None,
            arithmetic: Some(AmountArithmetic {
                multiplier: 2,
                offset: 0,
                divisor: None,
                rounding: None,
            }),
            departure_snapshot_required: false,
            target_slot: Some(0),
        };
        let mut hand_counts = BTreeMap::new();
        hand_counts.insert(SeatId(0), 3);
        hand_counts.insert(SeatId(1), 7);
        let ctx = ScalarEvalContextBlueprint {
            actor: SeatId(0),
            target_player: Some(SeatId(1)),
            event_amount: None,
            captured_characteristic: None,
            distinct_mana_colors: None,
            hand_counts,
            commander_casts: None,
            controller_speed: None,
            source_counter_kinds: None,
            source_total_counters: None,
            exposes_card_identities: false,
        };
        assert_eq!(evaluate_scalar_amount_blueprint(&bp, &ctx).unwrap(), 8);

        let mut leaky = ctx.clone();
        leaky.exposes_card_identities = true;
        assert_eq!(
            check_scalar_privacy_invariant(&bp, &leaky).unwrap_err().code,
            ErrorCode::ForeignPilot
        );
    }

    #[test]
    fn pub_cond_blueprint_validates_evaluates_and_checks_determinism() {
        let bp = PubCondBlueprint {
            schema_version: 6,
            envelope_version: 9,
            condition: PubCondKindBlueprint::PublicPowerAggregateAtLeast {
                characteristic: EffectiveStat::Power,
                reduction: PubCondReductionBlueprint::DistinctCount,
                minimum: 3,
                source_controller_only: true,
            },
        };
        let mut opp_lives = BTreeMap::new();
        opp_lives.insert(SeatId(1), 35);
        let lhs = PubCondSnapshotBlueprint {
            controller: SeatId(0),
            controller_life: 40,
            opponent_lives: opp_lives.clone(),
            controller_speed: 2,
            controller_creatures: vec![(obj(1, 1), 2, 2), (obj(2, 1), 4, 4), (obj(3, 1), 1, 1)],
            source_object: Some(obj(1, 1)),
            battlefield_color_counts: [1, 2, 3, 1, 1],
        };
        let mut rhs = lhs.clone();
        rhs.controller_creatures.reverse();
        assert!(evaluate_pub_cond_blueprint(&bp, &lhs).unwrap());
        assert!(check_pub_cond_determinism_invariant(&bp, &lhs, &rhs).is_ok());
    }

    #[test]
    fn apnap_blueprint_resolves_turn_order_and_guards_hidden_hand() {
        let bp = ApnapBlueprint {
            schema_version: 6,
            players: ApnapPlayersBlueprint::OtherPlayers,
            zone: ApnapZone::Hand,
            action: ApnapAction::Discard,
            count: ApnapCountBlueprint::Fixed { value: 1 },
            hidden: true,
            target_ref: None,
            prompt: Some("Discard a card.".into()),
        };
        let participants: BTreeSet<SeatId> = [SeatId(0), SeatId(2), SeatId(3)].into_iter().collect();
        let order = resolve_apnap_order(
            SeatId(2),
            &[SeatId(0), SeatId(1), SeatId(2), SeatId(3)],
            &participants,
        )
        .expect("APNAP order should resolve");
        assert_eq!(order, vec![SeatId(2), SeatId(3), SeatId(0)]);

        let mut submitted = BTreeMap::new();
        submitted.insert(SeatId(2), vec![obj(9, 1)]);
        let receipt = ApnapSeatOrderReceipt {
            active_seat: SeatId(2),
            turn_order: vec![SeatId(0), SeatId(1), SeatId(2), SeatId(3)],
            resolved_participants: order,
            submitted_by_seat: submitted,
            revealed_publicly: false,
        };
        assert!(check_apnap_privacy_and_determinism(&bp, &receipt, SeatId(2)).is_ok());
        assert_eq!(
            check_apnap_privacy_and_determinism(&bp, &receipt, SeatId(0))
                .unwrap_err()
                .code,
            ErrorCode::ForeignPilot
        );
    }

    #[test]
    fn hand_inspection_blueprint_enforces_foreign_pilot_and_conservation() {
        let bp = HandInspectionBlueprint {
            schema_version: 6,
            visibility: HandInspectionModeBlueprint::Look,
            action: HandInspectionActionBlueprint::Exile,
            player: HandInspectionBindingBlueprint::Controller,
            target: HandInspectionBindingBlueprint::TargetSlot { slot: 0 },
            filter: Some(HandInspectionFilterBlueprint {
                excluded_types: vec![CardType::Land],
                ..HandInspectionFilterBlueprint::default()
            }),
            optional_owner_play_tax: Some(2),
            defending_hand_observation_version: None,
        };
        let receipt = HandInspectionVisibilityReceipt {
            target_owner: SeatId(1),
            authorized_viewer: SeatId(0),
            public: false,
            exposed_cards: vec![obj(20, 1), obj(21, 1)],
            chosen_cards: vec![obj(21, 1)],
            exile_linked_source: Some(obj(99, 1)),
            play_tax_applied: Some(2),
        };
        assert!(check_hand_inspection_privacy_invariant(&bp, &receipt, SeatId(0)).is_ok());
        assert!(check_hand_inspection_privacy_invariant(&bp, &receipt, SeatId(1)).is_ok());
        assert_eq!(
            check_hand_inspection_privacy_invariant(&bp, &receipt, SeatId(2))
                .unwrap_err()
                .code,
            ErrorCode::ForeignPilot
        );
        assert!(
            check_hand_inspection_rollback_invariant(
                &[obj(20, 1), obj(21, 1)],
                &[obj(20, 1)],
                &[obj(21, 1)],
                HandInspectionActionBlueprint::Exile
            )
            .is_ok()
        );
    }

    #[test]
    fn graveyard_return_blueprint_validates_v1_v2_v3_and_incarnation_bump() {
        let bp_v3 = GraveyardReturnBlueprint {
            schema_version: 6,
            move_schema_version: 3,
            destination: GraveyardReturnDestBlueprint::Battlefield,
            tapped: true,
            timing: GraveyardReturnTimingBlueprint::Sorcery,
            entry_counter: Some(GraveyardReturnCounterBlueprint {
                version: 2,
                kind: CounterKind::Finality,
                amount: 1,
            }),
            followup: None,
            cost: GraveyardReturnCostBlueprint::ManaOnly,
            access: ActivationAccess::OwnGraveyard,
            mana_cost: mana(2, [0, 0, 1, 0, 0, 0]),
        };
        let committed = GraveyardReturnTransitionReceipt {
            owner: SeatId(0),
            actor: SeatId(0),
            source_before: obj(50, 1),
            source_after: Some(obj(50, 2)),
            from_zone: Zone::Graveyard,
            to_zone: Zone::Battlefield,
            entered_tapped: true,
            applied_counter: Some((CounterKind::Finality, 1)),
            life_before: 40,
            life_after: 40,
            skipped_next_turn_scheduled: false,
            mana_spent: mana(2, [0, 0, 1, 0, 0, 0]),
        };
        assert!(
            check_graveyard_return_rollback_invariant(
                &bp_v3,
                &[obj(50, 1)],
                &[],
                &committed,
                false
            )
            .is_ok()
        );

        let mut stale_inc = committed;
        stale_inc.source_after = Some(obj(50, 1));
        assert!(check_graveyard_return_privacy_and_ownership(&bp_v3, &stale_inc).is_err());

        let aborted = GraveyardReturnTransitionReceipt {
            source_after: None,
            ..committed
        };
        assert!(
            check_graveyard_return_rollback_invariant(
                &bp_v3,
                &[obj(50, 1)],
                &[obj(50, 1)],
                &aborted,
                true
            )
            .is_ok()
        );
    }

    #[test]
    fn blueprint_envelope_dispatcher_uses_exact_keys_and_gates_v6() {
        let valid = json!({
            "family": "public_condition",
            "schema_version": 6,
            "payload": {
                "schema_version": 6,
                "envelope_version": 1,
                "condition": {
                    "kind": "controller_max_speed",
                    "max_speed": 4
                }
            }
        });
        let parsed = parse_w8_blueprint_envelope(6, &valid).expect("v6 envelope should parse");
        assert_eq!(parsed.cards_est(), FAMILY_PUB_COND_CARDS_EST);

        assert!(parse_w8_blueprint_envelope(5, &valid).is_err());
        let extra = json!({
            "family": "public_condition",
            "schema_version": 6,
            "extra": true,
            "payload": {}
        });
        assert!(parse_w8_blueprint_envelope(6, &extra).is_err());
    }

    #[test]
    fn cross_family_rollback_and_negative_rejection_guards() {
        let bad_color_cond = PubCondBlueprint {
            schema_version: 6,
            envelope_version: 7,
            condition: PubCondKindBlueprint::PermanentColorIsMostCommon {
                color: ManaColor::Colorless,
                allow_tie: true,
            },
        };
        assert!(validate_pub_cond_blueprint(&bad_color_cond).is_err());

        let bad_hand = HandInspectionBlueprint {
            schema_version: 6,
            visibility: HandInspectionModeBlueprint::RevealSelectedThree,
            action: HandInspectionActionBlueprint::Exile,
            player: HandInspectionBindingBlueprint::Controller,
            target: HandInspectionBindingBlueprint::TargetSlot { slot: 0 },
            filter: Some(HandInspectionFilterBlueprint::default()),
            optional_owner_play_tax: None,
            defending_hand_observation_version: None,
        };
        assert!(validate_hand_inspection_blueprint(&bad_hand).is_err());

        let bad_observe_move = check_hand_inspection_rollback_invariant(
            &[obj(1, 1)],
            &[],
            &[obj(1, 1)],
            HandInspectionActionBlueprint::Observe,
        );
        assert!(bad_observe_move.is_err());

        let bad_gy_owner = GraveyardReturnBlueprint {
            schema_version: 6,
            move_schema_version: 1,
            destination: GraveyardReturnDestBlueprint::Hand,
            tapped: false,
            timing: GraveyardReturnTimingBlueprint::Instant,
            entry_counter: None,
            followup: None,
            cost: GraveyardReturnCostBlueprint::ManaOnly,
            access: ActivationAccess::OwnGraveyard,
            mana_cost: zero_mana_cost(),
        };
        assert!(validate_graveyard_return_blueprint(&bad_gy_owner).is_err());
    }
}
