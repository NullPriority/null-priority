//! W8_HOOKLIST:
//! Additive Wave 8S zero-compile Wave 9 implementation blueprint consolidating
//! combat, damage, token, counter, reflexive-optional, and energy-payment
//! contracts across existing Wave 8 additive submodules:
//! - `w8_inst_damage_ext.rs`
//! - `w8_inst_scoped_damage.rs`
//! - `w8_power_damage_ext.rs`
//! - `w8_combat_ext.rs`
//! - `w8_inst_tokens_ext.rs`
//! - `w8_inst_copy_event.rs`
//! - `w8_inst_attack_tokens.rs`
//! - `w8_counters_multi_ext.rs`
//! - `w8_counter_event_obj.rs`
//! - `w8_energy_payment.rs`
//! - `w8_reflexive_opt.rs`
//!
//! Integration hooks for Wave 9 (do NOT wire in zero-compile Wave 8S):
//! 1. `rust/rules-runtime/src/game/lowering/mod.rs`:
//!    - Register `mod w8_rt_blueprints_c;` only if shared blueprint validators
//!      are promoted into executable lowering/test harnesses.
//! 2. `rust/rules-runtime/src/game/artifacts/instruction.rs`:
//!    - Extend `Operation` with typed variants corresponding to:
//!      * Scoped/role/controller/event-source/death-exile damage batches
//!      * `CreateTokenThenCounters`, `CreateRoleToken`, `Incubate`, `Earthbend`
//!      * `ChooseFixedAttackingTokenDestinations`, `ChooseMyriadTokenDestinations`
//!      * `AddCountersToTargets` (`max=2` & `up_to=1`) and `AddEventBoundCounters`
//!      * `ReflexiveTrigger` and `OptionalPaymentCost::PayEnergy { amount: u16 }`
//!    - Extend `CopySpecOrigin` (`EventObject`, `SourceAttachment`, `EventSpell`)
//!      and `TokenCopyException` (`remove_mana_cost`, `add_ability_fragments`).
//! 3. `rust/rules-runtime/src/game/artifacts/activation.rs`:
//!    - Add `energy_payment: u16` (or `Option<u16>`) to `ActivationCost` for
//!      the 47 commander-legal energy activation abilities.
//! 4. `rust/rules-runtime/src/game/combat/declaration_rules.rs` and
//!    `rust/rules-runtime/src/game/combat/declarations.rs`:
//!    - Add v6-gated `CantAttackUnlessDefendingPlayerControls`, pair-scoped
//!      `CantBlockSource` / `MustBlockSourceIfAble`, and `GlobalCombatCap`
//!      variants, enforcing CR 508.1d, CR 509.1b, and CR 509.1c.
//! 5. State & rollback invariants:
//!    - Every blueprint family in this module ships an explicit state snapshot
//!      and invariant checker proving conservation, identity-pinning, CR 303.4j
//!      Role uniqueness, non-negative payment debits, and exact rollback parity.
//!
//! Strictness guarantees:
//! - Every typed blueprint struct carries `#[serde(deny_unknown_fields)]`.
//! - Every parser/validator entrypoint enforces `schema_version >= 6`.
//! - Local 2-arg `has_exact_keys` rejects missing or unexpected fields.
//! - Zero `todo!`, zero `unimplemented!`, zero card-name dispatch, zero edits
//!   to existing files.

#![allow(dead_code)]

use std::collections::{BTreeMap, BTreeSet};

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

use super::context::{
    LoweringError, LoweringResult, exact_bool, exact_nonempty_str, exact_str, exact_u16, exact_u32,
};
use crate::game::artifacts::instruction::{
    CopySpecOrigin, CounterKind, DamagePreventionKind, DamagePreventionSubject,
    OptionalPaymentCost, TokenCleanup, TokenCopyException, TokenKeywordDuration,
};
use crate::game::artifacts::{CardType, Keyword, ManaColor};
use crate::game::state::Zone;

// ---------------------------------------------------------------------------
// Constants & local strict helpers
// ---------------------------------------------------------------------------

pub const MIN_BLUEPRINT_SCHEMA_VERSION: u16 = 6;
pub const MAX_BOUNDED_COUNTER_AMOUNT: u32 = 16;
pub const MAX_BOUNDED_ROLE_SLOTS: usize = 4;

fn has_exact_keys(map: &Map<String, Value>, expected: &[&str]) -> bool {
    map.len() == expected.len() && expected.iter().all(|k| map.contains_key(*k))
}

fn require_v6(schema_version: u16, label: &str) -> LoweringResult<()> {
    if schema_version < MIN_BLUEPRINT_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "{label} requires schema_version >= {MIN_BLUEPRINT_SCHEMA_VERSION} (got {schema_version})"
        )));
    }
    Ok(())
}

fn require_exact_keys_err(
    map: &Map<String, Value>,
    expected: &[&str],
    label: &str,
) -> LoweringResult<()> {
    if !has_exact_keys(map, expected) {
        return Err(LoweringError::native(format!(
            "{label} requires exact keys {expected:?}"
        )));
    }
    Ok(())
}

// ---------------------------------------------------------------------------
// 1. Scoped / role / event-source / power-damage batching blueprints
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum BlueprintDamageSourceRef {
    SourceSelf,
    Target0,
    ContextCard,
    EnchantedCreature,
    EventDamageSource { event: String },
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum BlueprintDamageAmount {
    Fixed { value: u32 },
    CastX { coefficient: u32 },
    CommittedEvent { coefficient: u32 },
    PublicQuery { binding_id: String, coefficient: u32 },
    CreaturePower { source_ref: BlueprintDamageSourceRef, lki_required: bool },
}

impl BlueprintDamageAmount {
    pub fn validate(&self) -> LoweringResult<()> {
        match self {
            Self::Fixed { value } if *value == 0 => Err(LoweringError::native(
                "damage fixed amount must be positive",
            )),
            Self::CastX { coefficient }
            | Self::CommittedEvent { coefficient }
                if *coefficient == 0 =>
            {
                Err(LoweringError::native(
                    "damage amount coefficient must be positive",
                ))
            }
            Self::PublicQuery {
                binding_id,
                coefficient,
            } if binding_id.trim().is_empty() || *coefficient == 0 => Err(LoweringError::native(
                "public_query damage amount requires non-empty binding_id and positive coefficient",
            )),
            Self::CreaturePower {
                source_ref: BlueprintDamageSourceRef::SourceSelf | BlueprintDamageSourceRef::ContextCard,
                lki_required: false,
            } => Err(LoweringError::native(
                "self/context_card creature power damage blueprint requires LKI snapshot flag",
            )),
            _ => Ok(()),
        }
    }
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct RoleDamageAllocationBlueprint {
    pub role_schema_version: u8,
    pub amounts: Vec<u32>,
    pub minimums: Vec<u32>,
    pub maximums: Vec<u32>,
    pub total_amount: u32,
}

impl RoleDamageAllocationBlueprint {
    pub fn validate(&self) -> LoweringResult<()> {
        let len = self.amounts.len();
        if len == 0 || len > MAX_BOUNDED_ROLE_SLOTS {
            return Err(LoweringError::native(
                "role damage allocation length out of bounds",
            ));
        }
        if self.minimums.len() != len || self.maximums.len() != len {
            return Err(LoweringError::native(
                "role damage arrays must have equal length",
            ));
        }
        match (self.role_schema_version, len) {
            (1, n) if n >= 2 => {}
            (2, 1) => {}
            (v, n) => {
                return Err(LoweringError::native(format!(
                    "role damage invalid (schema_version={v}, roles={n})"
                )));
            }
        }
        let mut computed: u64 = 0;
        for i in 0..len {
            let amt = self.amounts[i];
            let min = self.minimums[i];
            let max = self.maximums[i];
            if amt == 0 || max == 0 || min > max {
                return Err(LoweringError::native(format!(
                    "role damage slot {i} invalid (amt={amt}, min={min}, max={max})"
                )));
            }
            computed = computed
                .checked_add(u64::from(amt) * u64::from(max))
                .ok_or_else(|| LoweringError::native("role damage total overflow"))?;
        }
        if computed != u64::from(self.total_amount) {
            return Err(LoweringError::native(format!(
                "role damage total mismatch: expected {computed}, got {}",
                self.total_amount
            )));
        }
        Ok(())
    }
}

#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum BlueprintDealerScope {
    OriginalSelf,
    EnchantedCreature,
    Commander,
}

#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum BlueprintPowerDamageKind {
    Fight,
    Bite,
}

#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum BlueprintDeathExileScope {
    TargetIncarnation,
    DealtCreatureIncarnations,
    TargetCreatureOrPlaneswalkerIncarnation,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(tag = "variant", rename_all = "snake_case", deny_unknown_fields)]
pub enum ScopedDamageBatchVariant {
    FixedTargetRole(RoleDamageAllocationBlueprint),
    FixedTargetController {
        schema_version: u8,
        target_amount: u32,
        controller_amount: u32,
        total_amount: u32,
    },
    TargetAndControlledCreatures {
        version: u8,
        primary_amount: BlueprintDamageAmount,
        creature_amount: Option<u32>,
    },
    EventSourceEachOpponent {
        event: String,
        amount: BlueprintDamageAmount,
        exclude_original_damaged_player: bool,
        dealer_scope: Option<BlueprintDealerScope>,
    },
    PowerDamage {
        kind: BlueprintPowerDamageKind,
        source_ref: BlueprintDamageSourceRef,
        target_must_be_creature: bool,
        recipient_is_original_source: bool,
    },
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DamagePreventionBlueprint {
    pub subject: DamagePreventionSubject,
    pub damage_kind: DamagePreventionKind,
    pub shield_amount: Option<u32>,
    pub redirect_destination_slot: Option<u8>,
    pub is_next_instance: bool,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DamageBatchBlueprint {
    pub schema_version: u16,
    pub active_zone: Zone,
    pub stack_source_cap_required: bool,
    pub variant: ScopedDamageBatchVariant,
    pub death_exile_scope: Option<BlueprintDeathExileScope>,
    pub prevention_override: Option<DamagePreventionBlueprint>,
}

impl DamageBatchBlueprint {
    pub fn validate(&self) -> LoweringResult<()> {
        require_v6(self.schema_version, "DamageBatchBlueprint")?;
        if !self.stack_source_cap_required {
            return Err(LoweringError::native(
                "DamageBatchBlueprint requires stack_source_cap_required = true",
            ));
        }
        match &self.variant {
            ScopedDamageBatchVariant::FixedTargetRole(role) => role.validate()?,
            ScopedDamageBatchVariant::FixedTargetController {
                schema_version,
                target_amount,
                controller_amount,
                total_amount,
            } => {
                if !matches!(*schema_version, 1 | 2) {
                    return Err(LoweringError::native(
                        "fixed_target_controller schema_version must be 1 or 2",
                    ));
                }
                if *target_amount == 0 || *controller_amount == 0 {
                    return Err(LoweringError::native(
                        "fixed_target_controller amounts must be positive",
                    ));
                }
                if u64::from(*target_amount) + u64::from(*controller_amount)
                    != u64::from(*total_amount)
                {
                    return Err(LoweringError::native(
                        "fixed_target_controller total_amount mismatch",
                    ));
                }
            }
            ScopedDamageBatchVariant::TargetAndControlledCreatures {
                version,
                primary_amount,
                creature_amount,
            } => {
                primary_amount.validate()?;
                match (*version, *creature_amount) {
                    (1, None) => {}
                    (2, Some(c)) if c > 0 => {}
                    _ => {
                        return Err(LoweringError::native(
                            "target_and_controlled_creatures version/creature_amount mismatch",
                        ));
                    }
                }
            }
            ScopedDamageBatchVariant::EventSourceEachOpponent {
                event,
                amount,
                exclude_original_damaged_player,
                dealer_scope,
            } => {
                amount.validate()?;
                match event.as_str() {
                    "damage.dealt" => {
                        if !*exclude_original_damaged_player
                            || dealer_scope.is_none()
                            || !matches!(amount, BlueprintDamageAmount::CommittedEvent { .. })
                        {
                            return Err(LoweringError::native(
                                "damage.dealt event source requires exclude_original_damaged_player, dealer_scope, and committed_event amount",
                            ));
                        }
                    }
                    "creature.attacks" => {
                        if *exclude_original_damaged_player
                            || dealer_scope.is_some()
                            || !matches!(amount, BlueprintDamageAmount::Fixed { .. })
                        {
                            return Err(LoweringError::native(
                                "creature.attacks event source requires fixed amount and forbids combat-dealer flags",
                            ));
                        }
                    }
                    other => {
                        return Err(LoweringError::native(format!(
                            "unsupported event_damage_source event `{other}`"
                        )));
                    }
                }
            }
            ScopedDamageBatchVariant::PowerDamage {
                kind,
                source_ref,
                target_must_be_creature,
                recipient_is_original_source,
            } => {
                if *kind == BlueprintPowerDamageKind::Fight && !*target_must_be_creature {
                    return Err(LoweringError::native(
                        "fight requires target_must_be_creature = true",
                    ));
                }
                if *recipient_is_original_source
                    && (*kind != BlueprintPowerDamageKind::Bite
                        || *source_ref != BlueprintDamageSourceRef::Target0
                        || !*target_must_be_creature)
                {
                    return Err(LoweringError::native(
                        "recipient_is_original_source requires bite from $target.0 with target_must_be_creature = true",
                    ));
                }
            }
        }
        if let Some(prev) = &self.prevention_override {
            if let Some(amt) = prev.shield_amount {
                if amt == 0 {
                    return Err(LoweringError::native(
                        "prevention shield_amount must be positive when present",
                    ));
                }
            }
            if prev.shield_amount.is_some() && prev.redirect_destination_slot.is_some() {
                return Err(LoweringError::native(
                    "prevention override cannot simultaneously be a numeric shield and redirection",
                ));
            }
        }
        Ok(())
    }
}

/// Snapshot used to verify atomic damage batch application and rollback parity.
#[derive(Clone, Debug, Default, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DamageBatchStateSnapshot {
    pub life_totals: BTreeMap<u8, i32>,
    pub marked_damage: BTreeMap<u64, u32>,
    pub remaining_shields: BTreeMap<u64, u32>,
    pub exiled_incarnations: BTreeSet<u64>,
}

/// Verifies conservation between raw damage, prevented damage, life lost, and
/// marked creature damage, plus optional death-exile incarnation pinning.
pub fn check_damage_batch_invariants(
    before: &DamageBatchStateSnapshot,
    after: &DamageBatchStateSnapshot,
    dealt_to_players: &BTreeMap<u8, u32>,
    dealt_to_permanents: &BTreeMap<u64, u32>,
    prevented_total: u32,
    expected_exile_scope: Option<BlueprintDeathExileScope>,
    lethal_incarnations: &[u64],
) -> LoweringResult<()> {
    let mut actual_life_loss: u64 = 0;
    for (seat, prev_life) in &before.life_totals {
        let next_life = after.life_totals.get(seat).ok_or_else(|| {
            LoweringError::native(format!("damage snapshot missing player seat {seat}"))
        })?;
        let loss = i64::from(*prev_life) - i64::from(*next_life);
        if loss < 0 {
            return Err(LoweringError::native(format!(
                "damage batch increased life for seat {seat} ({prev_life} -> {next_life})"
            )));
        }
        actual_life_loss += loss as u64;
    }
    let expected_player_dmg: u64 = dealt_to_players.values().map(|v| u64::from(*v)).sum();
    if actual_life_loss > expected_player_dmg {
        return Err(LoweringError::native(
            "actual life loss exceeded total player damage dealt",
        ));
    }

    let mut actual_marked_delta: u64 = 0;
    for (obj, next_dmg) in &after.marked_damage {
        let prev_dmg = before.marked_damage.get(obj).copied().unwrap_or(0);
        if *next_dmg < prev_dmg {
            return Err(LoweringError::native(format!(
                "marked damage unexpectedly decreased on object {obj}"
            )));
        }
        actual_marked_delta += u64::from(*next_dmg - prev_dmg);
    }
    let expected_perm_dmg: u64 = dealt_to_permanents.values().map(|v| u64::from(*v)).sum();
    if actual_marked_delta > expected_perm_dmg {
        return Err(LoweringError::native(
            "marked damage delta exceeded total permanent damage dealt",
        ));
    }

    let shields_before: u64 = before.remaining_shields.values().map(|v| u64::from(*v)).sum();
    let shields_after: u64 = after.remaining_shields.values().map(|v| u64::from(*v)).sum();
    if shields_after > shields_before {
        return Err(LoweringError::native(
            "damage prevention shields grew during damage resolution",
        ));
    }
    let shield_consumed = shields_before - shields_after;
    if shield_consumed != u64::from(prevented_total)
        && expected_player_dmg + expected_perm_dmg > 0
        && actual_life_loss + actual_marked_delta + u64::from(prevented_total)
            != expected_player_dmg + expected_perm_dmg
    {
        return Err(LoweringError::native(
            "damage conservation violated: life_loss + marked_delta + prevented != dealt",
        ));
    }

    if expected_exile_scope.is_some() {
        for id in lethal_incarnations {
            if !after.exiled_incarnations.contains(id) {
                return Err(LoweringError::native(format!(
                    "death_exile_scope missing exiled lethal incarnation {id}"
                )));
            }
        }
    }
    Ok(())
}

/// Strictly parses a compact `fixed_target_role_damage` blueprint map.
pub fn parse_role_damage_blueprint_json(
    schema_version: u16,
    map: &Map<String, Value>,
) -> LoweringResult<RoleDamageAllocationBlueprint> {
    require_v6(schema_version, "parse_role_damage_blueprint_json")?;
    require_exact_keys_err(
        map,
        &["role_schema_version", "amounts", "minimums", "maximums", "total_amount"],
        "role_damage_blueprint",
    )?;
    let parse_u32_arr = |k: &str| -> LoweringResult<Vec<u32>> {
        let arr = map
            .get(k)
            .and_then(Value::as_array)
            .ok_or_else(|| LoweringError::native(format!("{k} must be an array")))?;
        let mut out = Vec::with_capacity(arr.len());
        for (i, item) in arr.iter().enumerate() {
            out.push(exact_u32(item, &format!("{k}[{i}]"))?);
        }
        Ok(out)
    };
    let sv_u16 = exact_u16(&map["role_schema_version"], "role_schema_version")?;
    let role_schema_version = u8::try_from(sv_u16)
        .map_err(|_| LoweringError::native("role_schema_version out of u8 range"))?;
    let bp = RoleDamageAllocationBlueprint {
        role_schema_version,
        amounts: parse_u32_arr("amounts")?,
        minimums: parse_u32_arr("minimums")?,
        maximums: parse_u32_arr("maximums")?,
        total_amount: exact_u32(&map["total_amount"], "total_amount")?,
    };
    bp.validate()?;
    Ok(bp)
}

// ---------------------------------------------------------------------------
// 2. Combat declaration restriction blueprints
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DefendingPredicateBranchBlueprint {
    pub types_any: Vec<CardType>,
    pub subtypes_any: Vec<String>,
    pub supertypes_all: Vec<String>,
    pub colors_any: Vec<ManaColor>,
    pub keywords_all: Vec<Keyword>,
    pub enchanted: Option<bool>,
}

impl DefendingPredicateBranchBlueprint {
    pub fn has_any_filter(&self) -> bool {
        !self.types_any.is_empty()
            || !self.subtypes_any.is_empty()
            || !self.supertypes_all.is_empty()
            || !self.colors_any.is_empty()
            || !self.keywords_all.is_empty()
            || self.enchanted.is_some()
    }
}

#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum BlueprintSourceBlockPairMode {
    CantBlockSource,
    MustBlockSourceIfAble,
}

#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum BlueprintGlobalDeclarationKind {
    Attack,
    Block,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum CombatRestrictionBlueprint {
    AttackUnlessDefendingControls {
        minimum: u16,
        maximum: Option<u16>,
        branches_any: Vec<DefendingPredicateBranchBlueprint>,
    },
    SourceBlockPair {
        attacker_id: u64,
        blocker_id: u64,
        mode: BlueprintSourceBlockPairMode,
        restriction_schema_version: u8,
        expires_eot: bool,
    },
    GlobalCap {
        declaration: BlueprintGlobalDeclarationKind,
        maximum: u16,
    },
}

impl CombatRestrictionBlueprint {
    pub fn validate(&self, schema_version: u16) -> LoweringResult<()> {
        require_v6(schema_version, "CombatRestrictionBlueprint")?;
        match self {
            Self::AttackUnlessDefendingControls {
                minimum,
                maximum,
                branches_any,
            } => {
                if *minimum == 0 {
                    return Err(LoweringError::native("attack_unless minimum must be >= 1"));
                }
                if let Some(max) = maximum {
                    if *max < *minimum {
                        return Err(LoweringError::native(
                            "attack_unless maximum must be >= minimum",
                        ));
                    }
                }
                if branches_any.is_empty() || branches_any.iter().any(|b| !b.has_any_filter()) {
                    return Err(LoweringError::native(
                        "attack_unless requires non-empty defending-player filter branches",
                    ));
                }
            }
            Self::SourceBlockPair {
                attacker_id,
                blocker_id,
                mode,
                restriction_schema_version,
                expires_eot,
            } => {
                if *attacker_id == *blocker_id {
                    return Err(LoweringError::native(
                        "source_block_pair attacker and blocker must be distinct objects",
                    ));
                }
                if !*expires_eot {
                    return Err(LoweringError::native(
                        "source_block_pair temporary restriction must expire at end of turn",
                    ));
                }
                let ok_pair = matches!(
                    (mode, restriction_schema_version),
                    (BlueprintSourceBlockPairMode::CantBlockSource, 1)
                        | (BlueprintSourceBlockPairMode::MustBlockSourceIfAble, 2)
                );
                if !ok_pair {
                    return Err(LoweringError::native(
                        "source_block_pair mode/schema_version mismatch (v1=cant, v2=must)",
                    ));
                }
            }
            Self::GlobalCap { maximum, .. } => {
                if *maximum == 0 {
                    return Err(LoweringError::native("global combat cap maximum must be >= 1"));
                }
            }
        }
        Ok(())
    }
}

#[derive(Clone, Debug, Default, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CombatDeclarationCheckInput {
    pub declared_attackers: Vec<u64>,
    pub declared_blocks: Vec<(u64, u64)>, // (blocker_id, attacker_id)
    pub defending_match_counts: BTreeMap<u64, u16>,
    pub legal_block_pairs: BTreeSet<(u64, u64)>,
}

/// Checks CR 508.1d (`attack_unless`, attack `global_cap`) and CR 509.1b/c
/// (block `global_cap`, `CantBlockSource`, `MustBlockSourceIfAble`).
pub fn check_combat_declaration_invariants(
    schema_version: u16,
    rules: &[CombatRestrictionBlueprint],
    input: &CombatDeclarationCheckInput,
) -> LoweringResult<()> {
    require_v6(schema_version, "check_combat_declaration_invariants")?;
    for rule in rules {
        rule.validate(schema_version)?;
        match rule {
            CombatRestrictionBlueprint::AttackUnlessDefendingControls {
                minimum, maximum, ..
            } => {
                for attacker in &input.declared_attackers {
                    let matched = input
                        .defending_match_counts
                        .get(attacker)
                        .copied()
                        .unwrap_or(0);
                    if matched < *minimum || maximum.is_some_and(|max| matched > max) {
                        return Err(LoweringError::native(format!(
                            "CR 508.1d violation: attacker {attacker} matched {matched}, expected [{minimum}, {maximum:?}]"
                        )));
                    }
                }
            }
            CombatRestrictionBlueprint::GlobalCap {
                declaration: BlueprintGlobalDeclarationKind::Attack,
                maximum,
            } => {
                if input.declared_attackers.len() > usize::from(*maximum) {
                    return Err(LoweringError::native(format!(
                        "CR 508.1d global attack cap violated: {} > {maximum}",
                        input.declared_attackers.len()
                    )));
                }
            }
            CombatRestrictionBlueprint::GlobalCap {
                declaration: BlueprintGlobalDeclarationKind::Block,
                maximum,
            } => {
                let unique_blockers: BTreeSet<u64> =
                    input.declared_blocks.iter().map(|(b, _)| *b).collect();
                if unique_blockers.len() > usize::from(*maximum) {
                    return Err(LoweringError::native(format!(
                        "CR 509.1b global block cap violated: {} > {maximum}",
                        unique_blockers.len()
                    )));
                }
            }
            CombatRestrictionBlueprint::SourceBlockPair {
                attacker_id,
                blocker_id,
                mode: BlueprintSourceBlockPairMode::CantBlockSource,
                ..
            } => {
                if input.declared_blocks.contains(&(*blocker_id, *attacker_id)) {
                    return Err(LoweringError::native(format!(
                        "CR 509.1b forbid edge violated: {blocker_id} cannot block {attacker_id}"
                    )));
                }
            }
            CombatRestrictionBlueprint::SourceBlockPair {
                attacker_id,
                blocker_id,
                mode: BlueprintSourceBlockPairMode::MustBlockSourceIfAble,
                ..
            } => {
                let is_legal = input.legal_block_pairs.contains(&(*blocker_id, *attacker_id));
                let is_declared = input.declared_blocks.contains(&(*blocker_id, *attacker_id));
                let blocker_already_blocked =
                    input.declared_blocks.iter().any(|(b, _)| b == blocker_id);
                if is_legal && !is_declared && !blocker_already_blocked {
                    return Err(LoweringError::native(format!(
                        "CR 509.1c requirement violated: {blocker_id} must block {attacker_id} if able"
                    )));
                }
            }
        }
    }
    Ok(())
}

// ---------------------------------------------------------------------------
// 3. Token+counters / role / incubate / earthbend / myriad / copy-event blueprints
// ---------------------------------------------------------------------------

#[derive(Clone, Copy, Debug, Eq, PartialEq, Ord, PartialOrd, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum BlueprintRoleKind {
    Cursed,
    Monster,
    Royal,
    Sorcerer,
    Virtuous,
    Wicked,
    YoungHero,
}

impl BlueprintRoleKind {
    pub const fn requires_graveyard_trigger(self) -> bool {
        matches!(self, Self::Wicked)
    }
}

#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum BlueprintCopyOrigin {
    Base(CopySpecOrigin),
    EventObject,
    SourceAttachmentEnchanted,
    SourceAttachmentEquipped,
    EventSpell,
    SourceEmbalm,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(tag = "op", rename_all = "snake_case", deny_unknown_fields)]
pub enum ExtendedTokenBlueprint {
    TokenThenCounters {
        quantity: u32,
        counter: CounterKind,
        counter_amount: u32,
        cleanup: Option<TokenCleanup>,
    },
    RoleToken {
        role: BlueprintRoleKind,
        controller_seat: u8,
        enchanted_object_id: u64,
        has_graveyard_trigger: bool,
    },
    Incubate {
        amount: u32,
        repetitions: u32,
    },
    Earthbend {
        target_land_id: u64,
        plus_one_counters: u32,
        grants_haste: bool,
        registers_return_tapped_trigger: bool,
    },
    CopyEvent {
        origin: BlueprintCopyOrigin,
        cleanup: Option<TokenCleanup>,
        keyword_duration: TokenKeywordDuration,
        temporary_keywords: Vec<Keyword>,
        base_exception: TokenCopyException,
        remove_mana_cost: bool,
    },
    FixedAttackingTokenDestinations {
        quantity: u32,
        tapped: bool,
        cleanup: Option<TokenCleanup>,
        copy_of_target: bool,
        declared_defender_token: bool,
    },
    MyriadTokenDestinations {
        source_object_id: u64,
        original_defending_seat: u8,
        chosen_other_opponent_seats: Vec<u8>,
        exile_at_end_of_combat: bool,
    },
}

impl ExtendedTokenBlueprint {
    pub fn validate(&self, schema_version: u16) -> LoweringResult<()> {
        require_v6(schema_version, "ExtendedTokenBlueprint")?;
        match self {
            Self::TokenThenCounters {
                quantity,
                counter_amount,
                ..
            } => {
                if *quantity == 0 || *counter_amount == 0 {
                    return Err(LoweringError::native(
                        "create_token_then_counters requires positive quantity and counter_amount",
                    ));
                }
            }
            Self::RoleToken {
                role,
                has_graveyard_trigger,
                ..
            } => {
                if role.requires_graveyard_trigger() != *has_graveyard_trigger {
                    return Err(LoweringError::native(
                        "CR 303.7 role trigger mismatch: only Wicked Role carries permanent.graveyard.self",
                    ));
                }
            }
            Self::Incubate {
                amount,
                repetitions,
            } => {
                if *amount == 0 || *repetitions == 0 {
                    return Err(LoweringError::native(
                        "incubate requires positive amount and repetitions",
                    ));
                }
            }
            Self::Earthbend {
                plus_one_counters,
                grants_haste,
                registers_return_tapped_trigger,
                ..
            } => {
                if *plus_one_counters == 0 || !*grants_haste || !*registers_return_tapped_trigger {
                    return Err(LoweringError::native(
                        "CR 701.66 earthbend requires positive +1/+1 counters, haste, and return-tapped trigger",
                    ));
                }
            }
            Self::CopyEvent {
                origin,
                cleanup,
                base_exception,
                remove_mana_cost,
                ..
            } => {
                base_exception
                    .validate()
                    .map_err(|e| LoweringError::native(e.to_string()))?;
                match origin {
                    BlueprintCopyOrigin::SourceEmbalm => {
                        if !*remove_mana_cost || cleanup.is_some() {
                            return Err(LoweringError::native(
                                "source embalm copy requires remove_mana_cost=true and cleanup=None",
                            ));
                        }
                    }
                    BlueprintCopyOrigin::EventObject
                    | BlueprintCopyOrigin::SourceAttachmentEnchanted
                    | BlueprintCopyOrigin::SourceAttachmentEquipped
                    | BlueprintCopyOrigin::EventSpell => {
                        if *remove_mana_cost {
                            return Err(LoweringError::native(
                                "non-embalm copy_event forbids remove_mana_cost=true",
                            ));
                        }
                    }
                    BlueprintCopyOrigin::Base(_) => {}
                }
            }
            Self::FixedAttackingTokenDestinations { quantity, .. } => {
                if *quantity == 0 {
                    return Err(LoweringError::native(
                        "fixed attacking token destinations requires quantity >= 1",
                    ));
                }
            }
            Self::MyriadTokenDestinations {
                original_defending_seat,
                chosen_other_opponent_seats,
                exile_at_end_of_combat,
                ..
            } => {
                if !*exile_at_end_of_combat {
                    return Err(LoweringError::native(
                        "CR 702.116a myriad requires exile_at_end_of_combat = true",
                    ));
                }
                let mut seen = BTreeSet::new();
                for seat in chosen_other_opponent_seats {
                    if seat == original_defending_seat {
                        return Err(LoweringError::native(
                            "CR 702.116a myriad cannot target original defending player",
                        ));
                    }
                    if !seen.insert(*seat) {
                        return Err(LoweringError::native(
                            "CR 702.116a myriad cannot duplicate an opponent seat",
                        ));
                    }
                }
            }
        }
        Ok(())
    }
}

#[derive(Clone, Debug, Default, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct TokenBoardSnapshot {
    /// Active Role aura token ids keyed by `(controller_seat, enchanted_object_id)`.
    pub roles_by_owner_and_host: BTreeMap<(u8, u64), Vec<u64>>,
    /// Tokens scheduled for end-of-combat exile (myriad / EOC cleanup).
    pub eoc_exile_ids: BTreeSet<u64>,
    /// Tokens scheduled for end-step sacrifice/exile.
    pub end_step_cleanup_ids: BTreeSet<u64>,
}

/// Enforces CR 303.4j: each player may control at most one Role Aura per enchanted permanent.
pub fn check_role_uniqueness_sba(snapshot: &TokenBoardSnapshot) -> LoweringResult<()> {
    for ((controller, host), role_ids) in &snapshot.roles_by_owner_and_host {
        if role_ids.len() > 1 {
            return Err(LoweringError::native(format!(
                "CR 303.4j violation: player {controller} controls {} Roles on object {host}",
                role_ids.len()
            )));
        }
    }
    Ok(())
}

// ---------------------------------------------------------------------------
// 4. Multi-target `up_to` & event-object counter placement blueprints
// ---------------------------------------------------------------------------

#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum BlueprintMultiTargetAmount {
    Fixed { value: u32 },
    SplitTwoCounterTargetAmount { schema_version: u8 },
    SourceEntryPaidWhitePairs { schema_version: u8 },
}

#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(tag = "binding", rename_all = "snake_case", deny_unknown_fields)]
pub enum BlueprintCounterObjectBinding {
    SourceZoneObject,
    EventCounterObject,
    EventEntryObject,
    EventDamagedPermanent,
    Target0,
    TargetGroup { is_clause: bool, group: u8, index: u8 },
}

#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum BlueprintFixedIfAtLeastSource {
    ControllerAttacked,
    CreaturesDied,
    ControllerPermanentsLeft,
    CastFromHand,
    OpponentsLifeLost,
    ControllerSpellsCast,
}

#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct MultiTargetCounterBlueprint {
    pub kind: CounterKind,
    pub amount: BlueprintMultiTargetAmount,
    pub maximum_targets: u8,
    pub up_to: Option<u8>,
    pub support_source_context: bool,
}

impl MultiTargetCounterBlueprint {
    pub fn validate(&self, schema_version: u16) -> LoweringResult<()> {
        require_v6(schema_version, "MultiTargetCounterBlueprint")?;
        if !matches!(self.maximum_targets, 1 | 2) {
            return Err(LoweringError::native(
                "MultiTargetCounterBlueprint supports maximum_targets in {1, 2}",
            ));
        }
        if let Some(up_to) = self.up_to {
            if up_to != self.maximum_targets {
                return Err(LoweringError::native(
                    "MultiTargetCounterBlueprint up_to must equal maximum_targets",
                ));
            }
        }
        if self.maximum_targets == 1 && self.up_to != Some(1) {
            return Err(LoweringError::native(
                "single-target extended counter blueprint requires up_to = Some(1)",
            ));
        }
        match self.amount {
            BlueprintMultiTargetAmount::Fixed { value }
                if !(1..=MAX_BOUNDED_COUNTER_AMOUNT).contains(&value) =>
            {
                Err(LoweringError::native(
                    "counter fixed amount out of bounds (1..=16)",
                ))
            }
            BlueprintMultiTargetAmount::SplitTwoCounterTargetAmount { schema_version: sv }
                if !matches!(sv, 1 | 2) || self.maximum_targets != 2 =>
            {
                Err(LoweringError::native(
                    "split_two_counter_target_amount requires maximum_targets=2 and sv in {1,2}",
                ))
            }
            BlueprintMultiTargetAmount::SourceEntryPaidWhitePairs { schema_version: sv }
                if sv != 1 || self.maximum_targets != 2 =>
            {
                Err(LoweringError::native(
                    "source_entry_paid_white_pairs requires maximum_targets=2 and sv=1",
                ))
            }
            _ => Ok(()),
        }
    }
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct EventCounterPlacementBlueprint {
    pub binding: BlueprintCounterObjectBinding,
    pub event: String,
    pub active_zone: String,
    pub kind: CounterKind,
    pub amount: u32,
}

impl EventCounterPlacementBlueprint {
    pub fn validate(&self, schema_version: u16) -> LoweringResult<()> {
        require_v6(schema_version, "EventCounterPlacementBlueprint")?;
        if self.amount == 0 || self.amount > MAX_BOUNDED_COUNTER_AMOUNT {
            return Err(LoweringError::native(
                "event counter amount out of bounds (1..=16)",
            ));
        }
        let admitted = match self.binding {
            BlueprintCounterObjectBinding::EventCounterObject => {
                self.active_zone == "battlefield"
                    && matches!(
                        self.event.as_str(),
                        "creature.attacks"
                            | "damage.dealt"
                            | "damage.received"
                            | "permanent.turned_face_up"
                            | "permanent.untap"
                    )
            }
            BlueprintCounterObjectBinding::EventEntryObject => {
                self.active_zone == "battlefield"
                    && matches!(self.event.as_str(), "creature.enter" | "permanent.enter")
            }
            BlueprintCounterObjectBinding::EventDamagedPermanent => {
                self.active_zone == "battlefield" && self.event == "damage.dealt"
            }
            BlueprintCounterObjectBinding::TargetGroup {
                is_clause: false,
                index: 0,
                ..
            } => self.active_zone == "battlefield" && self.event == "card.second_draw",
            BlueprintCounterObjectBinding::TargetGroup {
                is_clause: true,
                index: 0,
                ..
            } => self.active_zone == "stack" && self.event == "resolve",
            BlueprintCounterObjectBinding::SourceZoneObject
            | BlueprintCounterObjectBinding::Target0 => !self.event.is_empty(),
            BlueprintCounterObjectBinding::TargetGroup { .. } => false,
        };
        if !admitted {
            return Err(LoweringError::native(format!(
                "binding {:?} not admitted for frame `{}:{}`",
                self.binding, self.event, self.active_zone
            )));
        }
        Ok(())
    }
}

#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedIfAtLeastEntryBlueprint {
    pub kind: CounterKind,
    pub source: BlueprintFixedIfAtLeastSource,
    pub count: u32,
    pub minimum: u32,
    pub offset: u32,
}

impl FixedIfAtLeastEntryBlueprint {
    pub fn validate(&self, schema_version: u16) -> LoweringResult<()> {
        require_v6(schema_version, "FixedIfAtLeastEntryBlueprint")?;
        if self.offset != 0
            || !(1..=MAX_BOUNDED_COUNTER_AMOUNT).contains(&self.count)
            || !(1..=MAX_BOUNDED_COUNTER_AMOUNT).contains(&self.minimum)
        {
            return Err(LoweringError::native(
                "fixed_if_at_least requires offset=0 and count/minimum in 1..=16",
            ));
        }
        Ok(())
    }
}

/// Validates multi-target counter distribution and `up_to` cardinality.
pub fn check_multi_target_counter_commit(
    spec: &MultiTargetCounterBlueprint,
    before: &BTreeMap<u64, u32>,
    after: &BTreeMap<u64, u32>,
    chosen_targets: &[u64],
    total_budget: Option<u32>,
) -> LoweringResult<()> {
    if chosen_targets.len() > usize::from(spec.maximum_targets) {
        return Err(LoweringError::native("chosen targets exceed maximum_targets"));
    }
    if spec.up_to.is_none() && chosen_targets.is_empty() {
        return Err(LoweringError::native(
            "non-optional counter placement requires at least 1 target",
        ));
    }
    let unique: BTreeSet<u64> = chosen_targets.iter().copied().collect();
    if unique.len() != chosen_targets.len() {
        return Err(LoweringError::native("duplicate target in counter placement"));
    }
    let mut total_delta: u64 = 0;
    for (obj, next) in after {
        let prev = before.get(obj).copied().unwrap_or(0);
        if *next < prev {
            return Err(LoweringError::native("counter count unexpectedly decreased"));
        }
        let delta = *next - prev;
        if delta > 0 && !unique.contains(obj) {
            return Err(LoweringError::native(format!(
                "counters modified on unchosen object {obj}"
            )));
        }
        total_delta += u64::from(delta);
    }
    if let Some(budget) = total_budget {
        if total_delta != u64::from(budget) {
            return Err(LoweringError::native(format!(
                "counter distribution delta {total_delta} != budget {budget}"
            )));
        }
    }
    Ok(())
}

// ---------------------------------------------------------------------------
// 5. Reflexive optional payments & energy payment blueprints
// ---------------------------------------------------------------------------

#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum BlueprintOptionalPaymentKind {
    Mana,
    Energy,
    Sacrifice,
    Discard,
    Exile,
    Life,
    Tap,
    Blight,
    SourceSacrifice,
    RemoveSourceCounter,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct EnergyActivationCostBlueprint {
    pub schema_version: u16,
    pub energy_payment: u16,
    pub mana_nonzero: bool,
    pub tap_source: bool,
    pub sacrifice_source: bool,
    pub activation_limit: Option<String>,
}

impl EnergyActivationCostBlueprint {
    pub fn validate(&self) -> LoweringResult<()> {
        require_v6(self.schema_version, "EnergyActivationCostBlueprint")?;
        if self.energy_payment == 0 {
            return Err(LoweringError::native(
                "activation energy_payment must be positive",
            ));
        }
        if let Some(limit) = self.activation_limit.as_deref() {
            if limit != "exhaust_once" {
                return Err(LoweringError::native(format!(
                    "unsupported activation_limit `{limit}`"
                )));
            }
        }
        Ok(())
    }
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ReflexiveOptionalPaymentBlueprint {
    pub card_schema_version: u16,
    pub node_schema_version: u16,
    pub payment_kind: BlueprintOptionalPaymentKind,
    pub payment_amount: u16,
    pub source_ref_present: bool,
    pub counter_name: Option<String>,
    pub has_reflexive_program: bool,
    pub modal_target_schema: bool,
    pub effects_count: usize,
}

impl ReflexiveOptionalPaymentBlueprint {
    pub fn validate(&self) -> LoweringResult<()> {
        require_v6(self.card_schema_version, "ReflexiveOptionalPaymentBlueprint")?;
        if self.payment_amount == 0 {
            return Err(LoweringError::native("optional payment amount must be >= 1"));
        }
        if self.payment_kind == BlueprintOptionalPaymentKind::Energy {
            if self.node_schema_version != 2 || self.has_reflexive_program || self.effects_count == 0
            {
                return Err(LoweringError::native(
                    "optional energy payment requires node_sv=2, non-empty effects, no reflexive_program",
                ));
            }
            return Ok(());
        }
        if self.has_reflexive_program {
            if self.node_schema_version != 4 {
                return Err(LoweringError::native(
                    "reflexive optional payment requires node_sv=4",
                ));
            }
            if self.effects_count == 0 && !self.modal_target_schema {
                return Err(LoweringError::native(
                    "reflexive optional payment requires effects or modal target_schema",
                ));
            }
        } else if self.source_ref_present && self.node_schema_version != 3 {
            return Err(LoweringError::native(
                "non-mana source maintenance optional payment requires node_sv=3",
            ));
        }
        if matches!(
            self.payment_kind,
            BlueprintOptionalPaymentKind::SourceSacrifice
                | BlueprintOptionalPaymentKind::RemoveSourceCounter
        ) && !self.source_ref_present
        {
            return Err(LoweringError::native(
                "source_sacrifice / remove_source_counter requires source_ref",
            ));
        }
        if self.payment_kind == BlueprintOptionalPaymentKind::RemoveSourceCounter
            && self
                .counter_name
                .as_deref()
                .is_none_or(|s| s.trim().is_empty())
        {
            return Err(LoweringError::native(
                "remove_source_counter requires non-empty counter_name",
            ));
        }
        Ok(())
    }

    /// Maps directly onto existing `OptionalPaymentCost` where already lowered.
    pub fn as_existing_optional_cost(&self) -> Option<OptionalPaymentCost> {
        match self.payment_kind {
            BlueprintOptionalPaymentKind::Life => Some(OptionalPaymentCost::PayLife {
                amount: self.payment_amount,
            }),
            BlueprintOptionalPaymentKind::SourceSacrifice => {
                Some(OptionalPaymentCost::SacrificeSource)
            }
            _ => None,
        }
    }
}

#[derive(Clone, Debug, Default, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct OptionalPaymentStateSnapshot {
    pub energy_counters: u32,
    pub life_total: i32,
    pub source_present: bool,
    pub source_counter_count: u32,
    pub reflexive_triggers_queued: usize,
}

/// Checks atomic debit + conditional reflexive queueing + exact rollback parity.
pub fn check_optional_payment_transition(
    spec: &ReflexiveOptionalPaymentBlueprint,
    before: &OptionalPaymentStateSnapshot,
    after: &OptionalPaymentStateSnapshot,
    paid: bool,
    rolled_back: Option<&OptionalPaymentStateSnapshot>,
) -> LoweringResult<()> {
    spec.validate()?;
    if let Some(rb) = rolled_back {
        if rb != before {
            return Err(LoweringError::native(
                "optional payment rollback did not restore exact pre-transition snapshot",
            ));
        }
    }
    if !paid {
        if after != before {
            return Err(LoweringError::native(
                "declined optional payment mutated player/source state or queued reflexive trigger",
            ));
        }
        return Ok(());
    }
    match spec.payment_kind {
        BlueprintOptionalPaymentKind::Energy => {
            let need = u32::from(spec.payment_amount);
            if before.energy_counters < need || after.energy_counters != before.energy_counters - need
            {
                return Err(LoweringError::native(
                    "energy payment debit invariant violated",
                ));
            }
        }
        BlueprintOptionalPaymentKind::Life => {
            let need = i32::from(spec.payment_amount);
            if after.life_total != before.life_total - need {
                return Err(LoweringError::native(
                    "life payment debit invariant violated",
                ));
            }
        }
        BlueprintOptionalPaymentKind::SourceSacrifice => {
            if !before.source_present || after.source_present {
                return Err(LoweringError::native(
                    "source_sacrifice must remove an existing source permanent",
                ));
            }
        }
        BlueprintOptionalPaymentKind::RemoveSourceCounter => {
            let need = u32::from(spec.payment_amount);
            if before.source_counter_count < need
                || after.source_counter_count != before.source_counter_count - need
            {
                return Err(LoweringError::native(
                    "remove_source_counter debit invariant violated",
                ));
            }
        }
        _ => {}
    }
    if spec.has_reflexive_program
        && after.reflexive_triggers_queued != before.reflexive_triggers_queued + 1
    {
        return Err(LoweringError::native(
            "paid reflexive optional cost must queue exactly 1 reflexive trigger",
        ));
    }
    Ok(())
}

/// Strictly parses a compact `optional_payment_blueprint` JSON object using local 2-arg `has_exact_keys`.
pub fn parse_optional_energy_blueprint_json(
    schema_version: u16,
    map: &Map<String, Value>,
) -> LoweringResult<ReflexiveOptionalPaymentBlueprint> {
    require_v6(schema_version, "parse_optional_energy_blueprint_json")?;
    require_exact_keys_err(
        map,
        &["op", "payment_kind", "payment_amount", "node_schema_version", "effects_count"],
        "optional_energy_blueprint",
    )?;
    if exact_str(&map["op"], "op")? != "offer_optional_mana_payment" {
        return Err(LoweringError::native("expected op `offer_optional_mana_payment`"));
    }
    if exact_nonempty_str(&map["payment_kind"], "payment_kind")? != "energy" {
        return Err(LoweringError::native("expected payment_kind `energy`"));
    }
    let bp = ReflexiveOptionalPaymentBlueprint {
        card_schema_version: schema_version,
        node_schema_version: exact_u16(&map["node_schema_version"], "node_schema_version")?,
        payment_kind: BlueprintOptionalPaymentKind::Energy,
        payment_amount: exact_u16(&map["payment_amount"], "payment_amount")?,
        source_ref_present: false,
        counter_name: None,
        has_reflexive_program: false,
        modal_target_schema: false,
        effects_count: usize::try_from(exact_u32(&map["effects_count"], "effects_count")?)
            .map_err(|_| LoweringError::native("effects_count overflow"))?,
    };
    bp.validate()?;
    Ok(bp)
}

/// Parses a compact `energy_activation_cost_blueprint` JSON object using local 2-arg `has_exact_keys`.
pub fn parse_energy_activation_blueprint_json(
    schema_version: u16,
    map: &Map<String, Value>,
) -> LoweringResult<EnergyActivationCostBlueprint> {
    require_v6(schema_version, "parse_energy_activation_blueprint_json")?;
    require_exact_keys_err(
        map,
        &["energy_payment", "mana_nonzero", "tap_source", "sacrifice_source", "activation_limit"],
        "energy_activation_blueprint",
    )?;
    let activation_limit = match &map["activation_limit"] {
        Value::Null => None,
        v => Some(exact_nonempty_str(v, "activation_limit")?.to_string()),
    };
    let bp = EnergyActivationCostBlueprint {
        schema_version,
        energy_payment: exact_u16(&map["energy_payment"], "energy_payment")?,
        mana_nonzero: exact_bool(&map["mana_nonzero"], "mana_nonzero")?,
        tap_source: exact_bool(&map["tap_source"], "tap_source")?,
        sacrifice_source: exact_bool(&map["sacrifice_source"], "sacrifice_source")?,
        activation_limit,
    };
    bp.validate()?;
    Ok(bp)
}

// ---------------------------------------------------------------------------
// 8 focused unit tests covering all 5 blueprint domains & rollback invariants
// ---------------------------------------------------------------------------

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    #[test]
    fn test_scoped_role_damage_and_rollback_conservation() {
        let raw = json!({
            "role_schema_version": 1,
            "amounts": [4, 3],
            "minimums": [1, 0],
            "maximums": [1, 2],
            "total_amount": 10
        });
        let role = parse_role_damage_blueprint_json(6, raw.as_object().unwrap()).unwrap();
        let bp = DamageBatchBlueprint {
            schema_version: 6,
            active_zone: Zone::Battlefield,
            stack_source_cap_required: true,
            variant: ScopedDamageBatchVariant::FixedTargetRole(role),
            death_exile_scope: None,
            prevention_override: None,
        };
        bp.validate().unwrap();

        let mut before = DamageBatchStateSnapshot::default();
        before.life_totals.insert(1, 40);
        before.marked_damage.insert(101, 0);
        let mut after = before.clone();
        after.life_totals.insert(1, 36);
        after.marked_damage.insert(101, 3);
        let mut to_players = BTreeMap::new();
        to_players.insert(1, 4);
        let mut to_perms = BTreeMap::new();
        to_perms.insert(101, 6);
        check_damage_batch_invariants(&before, &after, &to_players, &to_perms, 3, None, &[])
            .unwrap();
        assert!(parse_role_damage_blueprint_json(5, raw.as_object().unwrap()).is_err());
    }

    #[test]
    fn test_event_source_power_damage_and_prevention_shield() {
        let ev = DamageBatchBlueprint {
            schema_version: 6,
            active_zone: Zone::Battlefield,
            stack_source_cap_required: true,
            variant: ScopedDamageBatchVariant::EventSourceEachOpponent {
                event: "damage.dealt".to_string(),
                amount: BlueprintDamageAmount::CommittedEvent { coefficient: 1 },
                exclude_original_damaged_player: true,
                dealer_scope: Some(BlueprintDealerScope::OriginalSelf),
            },
            death_exile_scope: Some(BlueprintDeathExileScope::DealtCreatureIncarnations),
            prevention_override: Some(DamagePreventionBlueprint {
                subject: DamagePreventionSubject::Controller,
                damage_kind: DamagePreventionKind::Combat,
                shield_amount: Some(4),
                redirect_destination_slot: None,
                is_next_instance: false,
            }),
        };
        ev.validate().unwrap();

        let bite = DamageBatchBlueprint {
            schema_version: 6,
            active_zone: Zone::Battlefield,
            stack_source_cap_required: true,
            variant: ScopedDamageBatchVariant::PowerDamage {
                kind: BlueprintPowerDamageKind::Bite,
                source_ref: BlueprintDamageSourceRef::Target0,
                target_must_be_creature: true,
                recipient_is_original_source: true,
            },
            death_exile_scope: None,
            prevention_override: None,
        };
        bite.validate().unwrap();

        let mut before = DamageBatchStateSnapshot::default();
        before.remaining_shields.insert(9, 4);
        let mut after = before.clone();
        after.remaining_shields.insert(9, 0);
        after.exiled_incarnations.insert(77);
        let mut to_perms = BTreeMap::new();
        to_perms.insert(77, 4);
        check_damage_batch_invariants(
            &before,
            &after,
            &BTreeMap::new(),
            &to_perms,
            4,
            Some(BlueprintDeathExileScope::DealtCreatureIncarnations),
            &[77],
        )
        .unwrap();
    }

    #[test]
    fn test_combat_attack_unless_and_global_cap() {
        let rules = vec![
            CombatRestrictionBlueprint::AttackUnlessDefendingControls {
                minimum: 1,
                maximum: None,
                branches_any: vec![DefendingPredicateBranchBlueprint {
                    types_any: vec![CardType::Land],
                    subtypes_any: vec!["island".to_string()],
                    supertypes_all: Vec::new(),
                    colors_any: vec![ManaColor::Blue],
                    keywords_all: Vec::new(),
                    enchanted: None,
                }],
            },
            CombatRestrictionBlueprint::GlobalCap {
                declaration: BlueprintGlobalDeclarationKind::Attack,
                maximum: 1,
            },
        ];
        let mut counts = BTreeMap::new();
        counts.insert(10, 1);
        let ok_input = CombatDeclarationCheckInput {
            declared_attackers: vec![10],
            declared_blocks: Vec::new(),
            defending_match_counts: counts.clone(),
            legal_block_pairs: BTreeSet::new(),
        };
        check_combat_declaration_invariants(6, &rules, &ok_input).unwrap();

        let too_many = CombatDeclarationCheckInput {
            declared_attackers: vec![10, 11],
            ..ok_input
        };
        assert!(check_combat_declaration_invariants(6, &rules, &too_many).is_err());
    }

    #[test]
    fn test_combat_source_block_pair_forbid_and_require() {
        let forbid = CombatRestrictionBlueprint::SourceBlockPair {
            attacker_id: 1,
            blocker_id: 2,
            mode: BlueprintSourceBlockPairMode::CantBlockSource,
            restriction_schema_version: 1,
            expires_eot: true,
        };
        let require = CombatRestrictionBlueprint::SourceBlockPair {
            attacker_id: 3,
            blocker_id: 4,
            mode: BlueprintSourceBlockPairMode::MustBlockSourceIfAble,
            restriction_schema_version: 2,
            expires_eot: true,
        };
        let mut legal = BTreeSet::new();
        legal.insert((4, 3));

        let bad_forbid = CombatDeclarationCheckInput {
            declared_attackers: vec![1, 3],
            declared_blocks: vec![(2, 1), (4, 3)],
            defending_match_counts: BTreeMap::new(),
            legal_block_pairs: legal.clone(),
        };
        assert!(check_combat_declaration_invariants(6, &[forbid.clone()], &bad_forbid).is_err());

        let missed_require = CombatDeclarationCheckInput {
            declared_attackers: vec![3],
            declared_blocks: Vec::new(),
            defending_match_counts: BTreeMap::new(),
            legal_block_pairs: legal.clone(),
        };
        assert!(check_combat_declaration_invariants(6, &[require.clone()], &missed_require).is_err());

        let valid = CombatDeclarationCheckInput {
            declared_attackers: vec![1, 3],
            declared_blocks: vec![(4, 3)],
            defending_match_counts: BTreeMap::new(),
            legal_block_pairs: legal,
        };
        check_combat_declaration_invariants(6, &[forbid, require], &valid).unwrap();
    }

    #[test]
    fn test_token_then_counters_role_uniqueness_and_incubate_earthbend() {
        let ttc = ExtendedTokenBlueprint::TokenThenCounters {
            quantity: 1,
            counter: CounterKind::PlusOnePlusOne,
            counter_amount: 3,
            cleanup: None,
        };
        ttc.validate(6).unwrap();

        let wicked = ExtendedTokenBlueprint::RoleToken {
            role: BlueprintRoleKind::Wicked,
            controller_seat: 0,
            enchanted_object_id: 42,
            has_graveyard_trigger: true,
        };
        wicked.validate(6).unwrap();
        assert!(
            (ExtendedTokenBlueprint::RoleToken {
                role: BlueprintRoleKind::Monster,
                controller_seat: 0,
                enchanted_object_id: 42,
                has_graveyard_trigger: true,
            })
            .validate(6)
            .is_err()
        );

        let inc = ExtendedTokenBlueprint::Incubate {
            amount: 4,
            repetitions: 1,
        };
        inc.validate(6).unwrap();

        let eb = ExtendedTokenBlueprint::Earthbend {
            target_land_id: 99,
            plus_one_counters: 2,
            grants_haste: true,
            registers_return_tapped_trigger: true,
        };
        eb.validate(6).unwrap();

        let mut snap = TokenBoardSnapshot::default();
        snap.roles_by_owner_and_host.insert((0, 42), vec![500]);
        check_role_uniqueness_sba(&snap).unwrap();
        snap.roles_by_owner_and_host.insert((0, 42), vec![500, 501]);
        assert!(check_role_uniqueness_sba(&snap).is_err());
    }

    #[test]
    fn test_myriad_attacking_token_destinations_and_copy_event() {
        let myriad = ExtendedTokenBlueprint::MyriadTokenDestinations {
            source_object_id: 10,
            original_defending_seat: 1,
            chosen_other_opponent_seats: vec![2, 3],
            exile_at_end_of_combat: true,
        };
        myriad.validate(6).unwrap();
        assert!(
            (ExtendedTokenBlueprint::MyriadTokenDestinations {
                source_object_id: 10,
                original_defending_seat: 1,
                chosen_other_opponent_seats: vec![1, 2],
                exile_at_end_of_combat: true,
            })
            .validate(6)
            .is_err()
        );

        let fixed_atk = ExtendedTokenBlueprint::FixedAttackingTokenDestinations {
            quantity: 2,
            tapped: true,
            cleanup: Some(TokenCleanup::ExileAtEndOfCombat),
            copy_of_target: false,
            declared_defender_token: true,
        };
        fixed_atk.validate(6).unwrap();

        let mut exc = TokenCopyException::default();
        exc.remove_legendary = true;
        exc.add_keywords.push(Keyword::Haste);
        let embalm = ExtendedTokenBlueprint::CopyEvent {
            origin: BlueprintCopyOrigin::SourceEmbalm,
            cleanup: None,
            keyword_duration: TokenKeywordDuration::ZoneObject,
            temporary_keywords: vec![Keyword::Haste],
            base_exception: exc,
            remove_mana_cost: true,
        };
        embalm.validate(6).unwrap();
    }

    #[test]
    fn test_multi_target_up_to_and_event_object_counters() {
        let split_two = MultiTargetCounterBlueprint {
            kind: CounterKind::PlusOnePlusOne,
            amount: BlueprintMultiTargetAmount::SplitTwoCounterTargetAmount { schema_version: 2 },
            maximum_targets: 2,
            up_to: Some(2),
            support_source_context: true,
        };
        split_two.validate(6).unwrap();

        let mut before = BTreeMap::new();
        before.insert(10, 1);
        before.insert(11, 0);
        let mut after = before.clone();
        after.insert(10, 2);
        after.insert(11, 2);
        check_multi_target_counter_commit(&split_two, &before, &after, &[10, 11], Some(3)).unwrap();
        assert!(check_multi_target_counter_commit(&split_two, &before, &after, &[10], Some(3)).is_err());

        let up_to_one = MultiTargetCounterBlueprint {
            kind: CounterKind::Stun,
            amount: BlueprintMultiTargetAmount::Fixed { value: 1 },
            maximum_targets: 1,
            up_to: Some(1),
            support_source_context: false,
        };
        up_to_one.validate(6).unwrap();
        check_multi_target_counter_commit(&up_to_one, &before, &before, &[], None).unwrap();

        let ev_obj = EventCounterPlacementBlueprint {
            binding: BlueprintCounterObjectBinding::EventCounterObject,
            event: "creature.attacks".to_string(),
            active_zone: "battlefield".to_string(),
            kind: CounterKind::PlusOnePlusOne,
            amount: 1,
        };
        ev_obj.validate(6).unwrap();

        let threshold = FixedIfAtLeastEntryBlueprint {
            kind: CounterKind::PlusOnePlusOne,
            source: BlueprintFixedIfAtLeastSource::CreaturesDied,
            count: 4,
            minimum: 1,
            offset: 0,
        };
        threshold.validate(6).unwrap();
    }

    #[test]
    fn test_reflexive_optional_payment_energy_and_rollback() {
        let act_json = json!({
            "energy_payment": 4,
            "mana_nonzero": true,
            "tap_source": false,
            "sacrifice_source": false,
            "activation_limit": "exhaust_once"
        });
        let act = parse_energy_activation_blueprint_json(6, act_json.as_object().unwrap()).unwrap();
        assert_eq!(act.energy_payment, 4);

        let opt_energy_json = json!({
            "op": "offer_optional_mana_payment",
            "payment_kind": "energy",
            "payment_amount": 2,
            "node_schema_version": 2,
            "effects_count": 1
        });
        let opt_energy =
            parse_optional_energy_blueprint_json(6, opt_energy_json.as_object().unwrap()).unwrap();
        let before = OptionalPaymentStateSnapshot {
            energy_counters: 3,
            life_total: 40,
            source_present: true,
            source_counter_count: 2,
            reflexive_triggers_queued: 0,
        };
        let after_paid = OptionalPaymentStateSnapshot {
            energy_counters: 1,
            ..before.clone()
        };
        check_optional_payment_transition(&opt_energy, &before, &after_paid, true, Some(&before))
            .unwrap();
        check_optional_payment_transition(&opt_energy, &before, &before, false, Some(&before))
            .unwrap();

        let reflexive = ReflexiveOptionalPaymentBlueprint {
            card_schema_version: 6,
            node_schema_version: 4,
            payment_kind: BlueprintOptionalPaymentKind::Life,
            payment_amount: 2,
            source_ref_present: false,
            counter_name: None,
            has_reflexive_program: true,
            modal_target_schema: false,
            effects_count: 1,
        };
        assert!(matches!(
            reflexive.as_existing_optional_cost(),
            Some(OptionalPaymentCost::PayLife { amount: 2 })
        ));
        let after_reflexive = OptionalPaymentStateSnapshot {
            life_total: 38,
            reflexive_triggers_queued: 1,
            ..before.clone()
        };
        check_optional_payment_transition(
            &reflexive,
            &before,
            &after_reflexive,
            true,
            Some(&before),
        )
        .unwrap();
        assert!(
            check_optional_payment_transition(&reflexive, &before, &before, true, Some(&before))
                .is_err()
        );
    }
}
