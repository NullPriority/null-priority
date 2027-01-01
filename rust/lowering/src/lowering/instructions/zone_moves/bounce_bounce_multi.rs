//! W8_HOOKLIST:
//! Additive Wave 8E submodule for multi-target, dynamic-count, role-tagged, and
//! `$target_group.*` `return_permanent_targets_to_owner_hand` specs.
//!
//! Mined from `np_project_v6_wave7_final/results.jsonl` + `corpus_enriched_jsonl`:
//! - Total occurrences: 80 (79 unique cards, all 80 commander-legal; `program.schema_version = 2`).
//! - Single-target baseline (`cards: "$targets"`, `maximum_targets: 1`, no extra keys): 34 occurrences
//!   (already lowered by `w7_inst_exile_phase::lower_return_permanent_targets_to_owner_hand`).
//! - Non-single / dynamic / role-tagged / group-bound occurrences: **46 occurrences (45 unique cards)**:
//!   1. Fixed multi-target `maximum_targets: 2` (`cards: "$targets"`): 26 occurrences
//!      (e.g. *Counterintelligence*, *Horses of the Bruinen*, *Read the Tides* [x2], *Run Away Together*).
//!   2. Fixed multi-target `maximum_targets: 3` (`cards: "$targets"`): 4 occurrences
//!      (*Captivating Gyre*, *Sea God's Revenge*, *Baral's Expertise*, *Sea God's Scorn*).
//!   3. Fixed multi-target `maximum_targets: 6` (`cards: "$targets"`): 1 occurrence
//!      (*Aether Gale*).
//!   4. Dynamic `selected_target_count` (`announced_target_count: true`, `schema_version: 1`): 6 occurrences
//!      (*Scapegoat*, *Kiora's Dismissal*, *Vronos, Masked Inquisitor*, *The Theorist, Jace Beleren*,
//!       *Enigma Thief*, *Venser, Visionary Traveler*).
//!   5. Dynamic `cast_x_effect_amount` (`announced_target_count: true`, `coefficient: 1`, `schema_version: 1`): 4 occurrences
//!      (*Aether Tide*, *Alexi, Zephyr Mage*, *Turbulent Dreams*, *Distorting Wake*).
//!   6. Role-tagged multi-target (`target_roles: true`, `maximum_targets: 2`): 4 occurrences
//!      (*Aether Tradewinds*, *Peel from Reality*, *Churning Eddy*, *Rite of Undoing*).
//!   7. Group-bound target (`cards: "$target_group.clause_1"`, `maximum_targets: 1`): 1 occurrence
//!      (*Karn's Temporal Sundering*).
//!
//! 1. Module registration in `rust/rules-runtime/src/game/lowering/mod.rs`:
//!    ```ignore
//!    mod w8_bounce_multi;
//!    ```
//!
//! 2. Hook sites in `rust/rules-runtime/src/game/lowering/w7_inst_exile_phase.rs` /
//!    `rust/rules-runtime/src/game/lowering/instructions.rs`:
//!    - `lower_return_permanent_targets_to_owner_hand`:
//!      Delegate parsing/validation to `w8_bounce_multi::lower_return_permanent_targets_spec`
//!      (or `lower_return_permanent_targets_to_hand_if_single` while native
//!      `Operation::ReturnToHandTargets` is not yet added).
//!    - For `$target_group.<id>` (e.g. *Karn's Temporal Sundering*), resolve the group's
//!      target slice first and call `w8_bounce_multi::lower_return_permanent_target_group`.
//!    - Once native `Operation::ReturnToHandTargets { targets: Vec<u8> }` (plus dynamic
//!      announced count / group binding support) lands in `artifacts::instruction::Operation`,
//!      consume `ValidatedBounceTargets` directly with zero dropped target slots.
//!
//! Zero card-name dispatch, zero silent fallbacks, zero modifications to existing files.

#![allow(dead_code)]

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

use _np_rules_native::game::artifacts::TokenDefinition;
use _np_rules_native::game::artifacts::action_targets::{
    TargetCount, TargetGroup, TargetRequirement,
};
use _np_rules_native::game::artifacts::instruction::Operation;
use _np_rules_native::game::state::Zone;

use crate::lowering::context::{LoweringContext, LoweringResult, err};

/// Canonical opcode string for permanent-to-owner-hand target bounces.
pub(crate) const OP_RETURN_PERMANENT_TARGETS_TO_OWNER_HAND: &str =
    "return_permanent_targets_to_owner_hand";

/// Prefix for target-group bindings (e.g. `"$target_group.clause_1"`).
pub(crate) const TARGET_GROUP_PREFIX: &str = "$target_group.";

/// Exact allowed key sets for `return_permanent_targets_to_owner_hand`.
const BASE_KEYS: &[&str] = &["op", "cards", "maximum_targets"];
const ANNOUNCED_KEYS: &[&str] = &["op", "cards", "maximum_targets", "announced_target_count"];
const TARGET_ROLES_KEYS: &[&str] = &["op", "cards", "maximum_targets", "target_roles"];

/// Exact allowed key sets for dynamic `maximum_targets` objects.
const SELECTED_TARGET_COUNT_KEYS: &[&str] = &["kind", "schema_version"];
const CAST_X_EFFECT_AMOUNT_KEYS: &[&str] = &["coefficient", "kind", "schema_version"];

fn require_v6(ctx: &LoweringContext<'_>, op: &str) -> LoweringResult<()> {
    if ctx.schema_version < 6 {
        return Err(err(format!(
            "{op} requires schema_version >= 6, got {}",
            ctx.schema_version
        )));
    }
    Ok(())
}

use crate::lowering::context::require_exact_fields_labeled as require_exact_keys;

fn is_valid_group_id(group_id: &str) -> bool {
    !group_id.is_empty()
        && group_id
            .bytes()
            .all(|b| b.is_ascii_alphanumeric() || b == b'_')
}

fn is_battlefield_permanent_target(target: &TargetRequirement) -> bool {
    match target {
        TargetRequirement::Creature
        | TargetRequirement::Planeswalker
        | TargetRequirement::Battle
        | TargetRequirement::CreatureOrPlaneswalker
        | TargetRequirement::MentorAttackingCreature => true,
        TargetRequirement::Object { predicate } => predicate.zones == [Zone::Battlefield],
        TargetRequirement::ObjectAlternatives { predicates } => {
            !predicates.is_empty()
                && predicates
                    .iter()
                    .all(|predicate| predicate.zones == [Zone::Battlefield])
        }
        _ => false,
    }
}

fn is_resolving_ability(ctx: &LoweringContext<'_>) -> bool {
    let Some(ability) = ctx.current_ability else {
        return false;
    };
    let event = ability.event.as_str();
    event.starts_with("saga.chapter.")
        || crate::lowering::layouts_extra::has_checked_room_unlock(ctx)
        || matches!(
            event,
            "resolve"
                | "activate"
                | "permanent.enter"
                | "permanent.enter.self"
                | "permanent.leave"
                | "permanent.leave.self"
                | "permanent.die.self"
                | "permanent.graveyard.self"
                | "permanent.turned_face_up"
                | "permanent.attack.self"
                | "permanent.tap.self"
                | "artifact.enter"
                | "creature.enter"
                | "creature.dies"
                | "creature.dies.self"
                | "creature.attacks"
                | "creature.blocks"
                | "land.enter"
                | "spell.cast"
                | "spell.cast.self"
                | "combat.damage.player"
                | "combat.damage.self"
                | "damage.dealt"
                | "damage.dealt.self"
                | "step.begin"
                | "step.upkeep"
                | "step.end"
                | "card.cycled.self"
                | "card.drawn"
                | "card.second_draw"
                | "card.discarded"
                | "card.leave_graveyard"
                | "life.gained"
                | "object.became_target"
        )
}

fn exact_positive_u32(value: &Value, field: &str) -> LoweringResult<u32> {
    if value.is_boolean() || value.is_f64() {
        return Err(err(format!("field `{field}` must be a positive integer")));
    }
    let raw = value
        .as_u64()
        .ok_or_else(|| err(format!("field `{field}` must be a positive integer")))?;
    if raw == 0 || raw > u32::MAX as u64 {
        return Err(err(format!(
            "field `{field}` must be in 1..={}, got {raw}",
            u32::MAX
        )));
    }
    Ok(raw as u32)
}

/// Source binding for `return_permanent_targets_to_owner_hand.cards`.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub(crate) enum BounceTargetsSource {
    /// `"$targets"` — all permanent target slots on the resolving ability.
    AllTargets,
    /// `"$target_group.<group_id>"` — a named target group (e.g. `clause_1`).
    TargetGroup { group_id: String },
}

impl BounceTargetsSource {
    /// Parse strictly from the JSON `cards` string.
    pub(crate) fn parse_str(raw: &str) -> LoweringResult<Self> {
        if raw == "$targets" {
            return Ok(Self::AllTargets);
        }
        if let Some(group_id) = raw.strip_prefix(TARGET_GROUP_PREFIX) {
            if !is_valid_group_id(group_id) {
                return Err(err(format!(
                    "{OP_RETURN_PERMANENT_TARGETS_TO_OWNER_HAND} has invalid target group id `{group_id}`"
                )));
            }
            return Ok(Self::TargetGroup {
                group_id: group_id.to_string(),
            });
        }
        Err(err(format!(
            "{OP_RETURN_PERMANENT_TARGETS_TO_OWNER_HAND} unsupported `cards` binding `{raw}`"
        )))
    }

    pub(crate) fn validate(&self) -> LoweringResult<()> {
        match self {
            Self::AllTargets => Ok(()),
            Self::TargetGroup { group_id } => {
                if !is_valid_group_id(group_id) {
                    return Err(err(format!(
                        "{OP_RETURN_PERMANENT_TARGETS_TO_OWNER_HAND} invalid `group_id` `{group_id}`"
                    )));
                }
                Ok(())
            }
        }
    }
}

/// Strict typed representation of `return_permanent_targets_to_owner_hand.maximum_targets`.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub(crate) enum BounceMaxTargets {
    /// Positive integer upper bound (`1`, `2`, `3`, `6`, ...).
    Fixed { count: u32 },
    /// `{ "kind": "selected_target_count", "schema_version": 1 }` (e.g. *Scapegoat*).
    SelectedTargetCount { schema_version: u32 },
    /// `{ "kind": "cast_x_effect_amount", "coefficient": <pos u32>, "schema_version": 1 }`
    /// (e.g. *Aether Tide*, *Distorting Wake*).
    CastXEffectAmount {
        coefficient: u32,
        schema_version: u32,
    },
}

impl BounceMaxTargets {
    /// Parse strictly from the JSON `maximum_targets` value.
    pub(crate) fn parse_value(value: &Value) -> LoweringResult<Self> {
        match value {
            Value::Number(_) => Ok(Self::Fixed {
                count: exact_positive_u32(value, "maximum_targets")?,
            }),
            Value::Object(map) => {
                let kind = map
                    .get("kind")
                    .and_then(Value::as_str)
                    .ok_or_else(|| {
                        err(format!(
                            "{OP_RETURN_PERMANENT_TARGETS_TO_OWNER_HAND} dynamic `maximum_targets` requires string `kind`"
                        ))
                    })?;
                match kind {
                    "selected_target_count" => {
                        require_exact_keys(
                            map,
                            SELECTED_TARGET_COUNT_KEYS,
                            "maximum_targets.selected_target_count",
                        )?;
                        let sv = exact_positive_u32(
                            &map["schema_version"],
                            "maximum_targets.schema_version",
                        )?;
                        if sv != 1 {
                            return Err(err(format!(
                                "maximum_targets.selected_target_count requires schema_version == 1, got {sv}"
                            )));
                        }
                        Ok(Self::SelectedTargetCount { schema_version: sv })
                    }
                    "cast_x_effect_amount" => {
                        require_exact_keys(
                            map,
                            CAST_X_EFFECT_AMOUNT_KEYS,
                            "maximum_targets.cast_x_effect_amount",
                        )?;
                        let sv = exact_positive_u32(
                            &map["schema_version"],
                            "maximum_targets.schema_version",
                        )?;
                        if sv != 1 {
                            return Err(err(format!(
                                "maximum_targets.cast_x_effect_amount requires schema_version == 1, got {sv}"
                            )));
                        }
                        let coefficient =
                            exact_positive_u32(&map["coefficient"], "maximum_targets.coefficient")?;
                        Ok(Self::CastXEffectAmount {
                            coefficient,
                            schema_version: sv,
                        })
                    }
                    other => Err(err(format!(
                        "{OP_RETURN_PERMANENT_TARGETS_TO_OWNER_HAND} unsupported dynamic `maximum_targets.kind` `{other}`"
                    ))),
                }
            }
            _ => Err(err(format!(
                "{OP_RETURN_PERMANENT_TARGETS_TO_OWNER_HAND} `maximum_targets` must be a positive integer or typed object"
            ))),
        }
    }

    pub(crate) fn is_dynamic(&self) -> bool {
        !matches!(self, Self::Fixed { .. })
    }

    pub(crate) fn validate(&self) -> LoweringResult<()> {
        match *self {
            Self::Fixed { count } => {
                if count == 0 {
                    return Err(err(format!(
                        "{OP_RETURN_PERMANENT_TARGETS_TO_OWNER_HAND} `maximum_targets` must be >= 1"
                    )));
                }
                Ok(())
            }
            Self::SelectedTargetCount { schema_version } => {
                if schema_version != 1 {
                    return Err(err(format!(
                        "maximum_targets.selected_target_count requires schema_version == 1, got {schema_version}"
                    )));
                }
                Ok(())
            }
            Self::CastXEffectAmount {
                coefficient,
                schema_version,
            } => {
                if schema_version != 1 {
                    return Err(err(format!(
                        "maximum_targets.cast_x_effect_amount requires schema_version == 1, got {schema_version}"
                    )));
                }
                if coefficient == 0 {
                    return Err(err(
                        "maximum_targets.cast_x_effect_amount requires positive `coefficient`",
                    ));
                }
                Ok(())
            }
        }
    }
}

/// Complete strict typed spec for `return_permanent_targets_to_owner_hand`.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct ReturnPermanentTargetsSpec {
    pub(crate) source: BounceTargetsSource,
    pub(crate) max_targets: BounceMaxTargets,
    pub(crate) announced_target_count: bool,
    pub(crate) target_roles: bool,
}

impl ReturnPermanentTargetsSpec {
    /// Parse strictly from a JSON instruction object map.
    pub(crate) fn parse_from_map(map: &Map<String, Value>) -> LoweringResult<Self> {
        let op = map
            .get("op")
            .and_then(Value::as_str)
            .ok_or_else(|| err("missing string `op` field"))?;
        if op != OP_RETURN_PERMANENT_TARGETS_TO_OWNER_HAND {
            return Err(err(format!(
                "expected op `{OP_RETURN_PERMANENT_TARGETS_TO_OWNER_HAND}`, got `{op}`"
            )));
        }

        let has_announced = map.contains_key("announced_target_count");
        let has_roles = map.contains_key("target_roles");
        if has_announced && has_roles {
            return Err(err(format!(
                "{OP_RETURN_PERMANENT_TARGETS_TO_OWNER_HAND} cannot combine `announced_target_count` and `target_roles`"
            )));
        }

        let announced_target_count = if has_announced {
            require_exact_keys(
                map,
                ANNOUNCED_KEYS,
                OP_RETURN_PERMANENT_TARGETS_TO_OWNER_HAND,
            )?;
            match map["announced_target_count"].as_bool() {
                Some(true) => true,
                _ => {
                    return Err(err(format!(
                        "{OP_RETURN_PERMANENT_TARGETS_TO_OWNER_HAND} `announced_target_count` must be literal `true`"
                    )));
                }
            }
        } else {
            false
        };

        let target_roles = if has_roles {
            require_exact_keys(
                map,
                TARGET_ROLES_KEYS,
                OP_RETURN_PERMANENT_TARGETS_TO_OWNER_HAND,
            )?;
            match map["target_roles"].as_bool() {
                Some(true) => true,
                _ => {
                    return Err(err(format!(
                        "{OP_RETURN_PERMANENT_TARGETS_TO_OWNER_HAND} `target_roles` must be literal `true`"
                    )));
                }
            }
        } else {
            false
        };

        if !has_announced && !has_roles {
            require_exact_keys(map, BASE_KEYS, OP_RETURN_PERMANENT_TARGETS_TO_OWNER_HAND)?;
        }

        let raw_cards = map["cards"].as_str().ok_or_else(|| {
            err(format!(
                "{OP_RETURN_PERMANENT_TARGETS_TO_OWNER_HAND} requires string `cards` field"
            ))
        })?;
        let source = BounceTargetsSource::parse_str(raw_cards)?;
        let max_targets = BounceMaxTargets::parse_value(&map["maximum_targets"])?;

        let spec = Self {
            source,
            max_targets,
            announced_target_count,
            target_roles,
        };
        spec.validate()?;
        Ok(spec)
    }

    /// Parse strictly from a JSON `Value`.
    pub(crate) fn parse_from_value(value: &Value) -> LoweringResult<Self> {
        let map = value.as_object().ok_or_else(|| {
            err(format!(
                "{OP_RETURN_PERMANENT_TARGETS_TO_OWNER_HAND} node must be a JSON object"
            ))
        })?;
        Self::parse_from_map(map)
    }

    /// Validate structural invariants between source, bound, and flags.
    pub(crate) fn validate(&self) -> LoweringResult<()> {
        self.source.validate()?;
        self.max_targets.validate()?;

        if self.announced_target_count && self.target_roles {
            return Err(err(format!(
                "{OP_RETURN_PERMANENT_TARGETS_TO_OWNER_HAND} cannot combine `announced_target_count` and `target_roles`"
            )));
        }
        if self.max_targets.is_dynamic() && !self.announced_target_count {
            return Err(err(format!(
                "{OP_RETURN_PERMANENT_TARGETS_TO_OWNER_HAND} dynamic `maximum_targets` requires `announced_target_count: true`"
            )));
        }
        if self.announced_target_count && !self.max_targets.is_dynamic() {
            return Err(err(format!(
                "{OP_RETURN_PERMANENT_TARGETS_TO_OWNER_HAND} `announced_target_count: true` requires dynamic `maximum_targets`"
            )));
        }
        if self.announced_target_count && !matches!(self.source, BounceTargetsSource::AllTargets) {
            return Err(err(format!(
                "{OP_RETURN_PERMANENT_TARGETS_TO_OWNER_HAND} `announced_target_count: true` requires `cards: \"$targets\"`"
            )));
        }
        if self.target_roles {
            if !matches!(self.source, BounceTargetsSource::AllTargets) {
                return Err(err(format!(
                    "{OP_RETURN_PERMANENT_TARGETS_TO_OWNER_HAND} `target_roles: true` requires `cards: \"$targets\"`"
                )));
            }
            match self.max_targets {
                BounceMaxTargets::Fixed { count } if count >= 2 => {}
                _ => {
                    return Err(err(format!(
                        "{OP_RETURN_PERMANENT_TARGETS_TO_OWNER_HAND} `target_roles: true` requires fixed `maximum_targets >= 2`"
                    )));
                }
            }
        }
        if matches!(self.source, BounceTargetsSource::TargetGroup { .. })
            && !matches!(self.max_targets, BounceMaxTargets::Fixed { .. })
        {
            return Err(err(format!(
                "{OP_RETURN_PERMANENT_TARGETS_TO_OWNER_HAND} `$target_group.*` requires fixed integer `maximum_targets`"
            )));
        }
        Ok(())
    }

    /// True if this spec represents the single-target baseline already representable
    /// by `Operation::ReturnToHand { target: 0 }`.
    pub(crate) fn is_single_all_targets(&self) -> bool {
        self.source == BounceTargetsSource::AllTargets
            && !self.announced_target_count
            && !self.target_roles
            && self.max_targets == BounceMaxTargets::Fixed { count: 1 }
    }

    /// True if this spec represents a fixed multi-target `$targets` bounce
    /// directly representable by `Operation::ReturnToHandTargets { targets }`
    /// (`2..=4` battlefield permanent target slots, matching `maximum_targets`,
    /// with no dynamic count or group binding; `target_roles: true` is lossless
    /// once each role group has been lowered to its own battlefield permanent slot).
    pub(crate) fn is_fixed_multi_all_targets(&self, target_slots_len: usize) -> bool {
        self.source == BounceTargetsSource::AllTargets
            && !self.announced_target_count
            && (2..=4).contains(&target_slots_len)
            && self.max_targets
                == BounceMaxTargets::Fixed {
                    count: target_slots_len as u32,
                }
    }
}

/// Validated, slot-checked bounce specification ready for native lowering once
/// `Operation::ReturnToHandTargets` (and dynamic/group bindings) are wired.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
pub(crate) struct ValidatedBounceTargets {
    pub(crate) spec: ReturnPermanentTargetsSpec,
    pub(crate) target_slots: Vec<u8>,
}

impl ValidatedBounceTargets {
    /// Fail-closed description of the missing native `Operation` contract when
    /// this spec cannot be represented by single-target `Operation::ReturnToHand`.
    pub(crate) fn missing_native_reason(&self) -> String {
        match (&self.spec.source, self.spec.max_targets) {
            (BounceTargetsSource::TargetGroup { group_id }, BounceMaxTargets::Fixed { count }) => {
                format!(
                    "{OP_RETURN_PERMANENT_TARGETS_TO_OWNER_HAND} requires native Operation::ReturnToHandTargets with target group `{group_id}` (maximum_targets={count}, target_slots={})",
                    self.target_slots.len()
                )
            }
            (_, BounceMaxTargets::SelectedTargetCount { schema_version }) => {
                format!(
                    "{OP_RETURN_PERMANENT_TARGETS_TO_OWNER_HAND} requires native Operation::ReturnToHandTargets with `announced_target_count` / `selected_target_count` (sv={schema_version}, target_slots={})",
                    self.target_slots.len()
                )
            }
            (
                _,
                BounceMaxTargets::CastXEffectAmount {
                    coefficient,
                    schema_version,
                },
            ) => {
                format!(
                    "{OP_RETURN_PERMANENT_TARGETS_TO_OWNER_HAND} requires native Operation::ReturnToHandTargets with `announced_target_count` / `cast_x_effect_amount` (coefficient={coefficient}, sv={schema_version}, target_slots={})",
                    self.target_slots.len()
                )
            }
            (_, BounceMaxTargets::Fixed { count }) if self.spec.target_roles => {
                format!(
                    "{OP_RETURN_PERMANENT_TARGETS_TO_OWNER_HAND} requires native Operation::ReturnToHandTargets with `target_roles` (maximum_targets={count}, target_slots={})",
                    self.target_slots.len()
                )
            }
            (_, BounceMaxTargets::Fixed { count }) => {
                format!(
                    "{OP_RETURN_PERMANENT_TARGETS_TO_OWNER_HAND} requires native Operation::ReturnToHandTargets {{ targets: Vec<u8> }} (maximum_targets={count}, target_slots={})",
                    self.target_slots.len()
                )
            }
        }
    }
}

fn validate_target_slice(targets: &[TargetRequirement]) -> LoweringResult<Vec<u8>> {
    if targets.is_empty() {
        return Err(err(format!(
            "{OP_RETURN_PERMANENT_TARGETS_TO_OWNER_HAND} requires at least 1 battlefield permanent target slot"
        )));
    }
    if targets.len() > u8::MAX as usize {
        return Err(err(format!(
            "{OP_RETURN_PERMANENT_TARGETS_TO_OWNER_HAND} exceeds u8 target slot limit: {}",
            targets.len()
        )));
    }
    if !targets.iter().all(is_battlefield_permanent_target) {
        return Err(err(format!(
            "{OP_RETURN_PERMANENT_TARGETS_TO_OWNER_HAND} requires battlefield permanent targets"
        )));
    }
    Ok((0..targets.len() as u8).collect())
}

/// Strictly parse and validate a `return_permanent_targets_to_owner_hand` instruction
/// under schema-v6 and resolving-ability gating against `targets`.
pub(crate) fn lower_return_permanent_targets_spec(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
) -> LoweringResult<ValidatedBounceTargets> {
    require_v6(ctx, OP_RETURN_PERMANENT_TARGETS_TO_OWNER_HAND)?;
    if !is_resolving_ability(ctx) {
        return Err(err(format!(
            "{OP_RETURN_PERMANENT_TARGETS_TO_OWNER_HAND} requires a resolving ability frame"
        )));
    }
    let spec = ReturnPermanentTargetsSpec::parse_from_map(map)?;
    let target_slots = validate_target_slice(targets)?;

    match spec.max_targets {
        BounceMaxTargets::Fixed { count } => {
            if spec.target_roles && target_slots.len() as u32 != count {
                return Err(err(format!(
                    "{OP_RETURN_PERMANENT_TARGETS_TO_OWNER_HAND} `target_roles: true` requires exactly {count} target slot(s), got {}",
                    target_slots.len()
                )));
            }
            if target_slots.len() as u32 > count {
                return Err(err(format!(
                    "{OP_RETURN_PERMANENT_TARGETS_TO_OWNER_HAND} expected 1..={count} target slot(s), got {}",
                    target_slots.len()
                )));
            }
        }
        BounceMaxTargets::SelectedTargetCount { .. }
        | BounceMaxTargets::CastXEffectAmount { .. } => {
            // Dynamic announced counts validate that at least one permanent target slot exists;
            // exact chosen count is checked at cast/activation/resolution time.
        }
    }

    Ok(ValidatedBounceTargets { spec, target_slots })
}

/// Strictly parse and validate a `$target_group.<id>` bounce instruction against the
/// already-resolved slice of targets belonging to that group.
pub(crate) fn lower_return_permanent_target_group(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    group_targets: &[TargetRequirement],
) -> LoweringResult<ValidatedBounceTargets> {
    let validated = lower_return_permanent_targets_spec(ctx, map, group_targets)?;
    if !matches!(
        validated.spec.source,
        BounceTargetsSource::TargetGroup { .. }
    ) {
        return Err(err(format!(
            "{OP_RETURN_PERMANENT_TARGETS_TO_OWNER_HAND} expected `$target_group.<id>` source"
        )));
    }
    Ok(validated)
}

/// Compatibility helper matching `lowering::instructions::Handler`:
/// - lowers single-target `$targets` (`maximum_targets == 1`, 1 slot) into
///   [`Operation::ReturnToHand`],
/// - lowers fixed multi-target `$targets` (`maximum_targets == target_slots.len()`
///   for `2..=4` battlefield permanent target slots, including `target_roles: true`
///   when each role group occupies its own target slot) into
///   [`Operation::ReturnToHandTargets`],
/// - and fails closed with the exact missing native contract reason for
///   dynamic (`announced_target_count` / `selected_target_count` /
///   `cast_x_effect_amount`), `$target_group.*`, `> 4` targets,
///   and partial flat-slot shapes.
pub(crate) fn lower_return_permanent_targets_to_hand_if_single(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    let validated = lower_return_permanent_targets_spec(ctx, map, targets)?;
    if validated.spec.is_single_all_targets() && validated.target_slots == [0] {
        let op = Operation::ReturnToHand { target: 0 };
        op.validate()
            .map_err(|e| err(format!("invalid ReturnToHand operation: {}", e.detail)))?;
        return Ok(op);
    }
    if validated
        .spec
        .is_fixed_multi_all_targets(validated.target_slots.len())
    {
        let op = Operation::ReturnToHandTargets {
            targets: validated.target_slots,
        };
        op.validate()
            .map_err(|e| err(format!("invalid ReturnToHandTargets operation: {}", e.detail)))?;
        return Ok(op);
    }
    Err(err(validated.missing_native_reason()))
}

/// The upper fixed cardinalities use a grouped declaration so the offer and
/// command share the same distinct-object contract.
pub(crate) fn requires_fixed_bounce_group(schema: &Value, effects: &[Value]) -> bool {
    let Some(count @ 5..=6) = schema.get("count").and_then(Value::as_u64) else {
        return false;
    };
    let [effect] = effects else { return false };
    effect.as_object().is_some_and(|map| map.len() == 3)
        && effect["op"] == OP_RETURN_PERMANENT_TARGETS_TO_OWNER_HAND
        && effect["cards"] == "$targets"
        && effect["maximum_targets"].as_u64() == Some(count)
}

/// An up-to bounce has one optional group in source order, including when its
/// operation is behind the controller's resolution choice.
pub(crate) fn requires_ranged_bounce_group(schema: &Value, effects: &[Value]) -> bool {
    let Some(maximum @ 2..=4) = schema.get("up_to").and_then(Value::as_u64) else {
        return false;
    };
    let Some(first) = effects.first() else { return false };
    let node = if first["op"] == "offer_optional_effect" {
        let Some([child]) = first["effects"].as_array().map(Vec::as_slice) else {
            return false;
        };
        child
    } else {
        first
    };
    node.as_object().is_some_and(|map| map.len() == 3)
        && node["op"] == OP_RETURN_PERMANENT_TARGETS_TO_OWNER_HAND
        && node["cards"] == "$targets"
        && node["maximum_targets"].as_u64() == Some(maximum)
}

pub(crate) fn try_lower_optional_group_bounce(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    groups: &[TargetGroup],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Option<Operation>> {
    let Some([child]) = map.get("effects").and_then(Value::as_array).map(Vec::as_slice) else {
        return Ok(None);
    };
    if child["op"] != OP_RETURN_PERMANENT_TARGETS_TO_OWNER_HAND {
        return Ok(None);
    }
    require_exact_keys(map, &["op", "player", "effects"], "optional group bounce")?;
    if map["player"] != "$controller"
        || !ctx.current_ability.is_some_and(|ability| {
            ability.event == "permanent.enter.self" && ability.active_zone == "battlefield"
        })
        || !matches!(groups, [group] if group.count.is_up_to() && group.count.fixed_maximum() == Some(2)
            && crate::lowering::targets::is_creature_target_list(std::slice::from_ref(&group.requirement)))
    {
        return Err(err("optional group bounce requires one up-to-two creature group on self entry"));
    }
    let body = lower_return_permanent_targets_with_group(
        ctx, child.as_object().ok_or_else(|| err("group bounce body must be an object"))?, targets, groups, derivatives,
    )?;
    Ok(Some(Operation::OptionalControlled {
        optional: _np_rules_native::game::artifacts::recipient::OptionalControlled {
            actor: _np_rules_native::game::artifacts::RecipientRef::Controller,
            body: vec![body],
        },
    }))
}

/// Lower `return_permanent_targets_to_owner_hand` backed by a single
/// [`TargetGroup`] carrying `TargetCount::Fixed(max)`, `TargetCount::UpTo(max)`,
/// or `TargetCount::Range { minimum, maximum }`.
///
/// Expands target slots to `0..max as u8`, within the operation bound of six.
/// Ranged groups remain limited to four. Fails closed on
/// dynamic counts (`AnnouncedX`, `AnyNumber`, `PaidAddon`), multiple groups,
/// non-empty flat `targets`, division specs, `$target_group.*` /
/// `announced_target_count` / `target_roles` or mismatched `maximum_targets`.
pub(crate) fn lower_return_permanent_targets_with_group(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    target_groups: &[TargetGroup],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if target_groups.is_empty() {
        return lower_return_permanent_targets_to_hand_if_single(ctx, map, targets, derivatives);
    }
    require_v6(ctx, OP_RETURN_PERMANENT_TARGETS_TO_OWNER_HAND)?;
    if !is_resolving_ability(ctx) {
        return Err(err(format!(
            "{OP_RETURN_PERMANENT_TARGETS_TO_OWNER_HAND} requires a resolving ability frame"
        )));
    }
    if !targets.is_empty() {
        return Err(err(format!(
            "{OP_RETURN_PERMANENT_TARGETS_TO_OWNER_HAND} cannot mix flat targets with target_groups"
        )));
    }
    let [group] = target_groups else {
        return Err(err(format!(
            "{OP_RETURN_PERMANENT_TARGETS_TO_OWNER_HAND} ranged target_groups requires exactly 1 group, got {}",
            target_groups.len()
        )));
    };
    if group.division.is_some() || group.division_spec.is_some() {
        return Err(err(format!(
            "{OP_RETURN_PERMANENT_TARGETS_TO_OWNER_HAND} does not support divided target groups"
        )));
    }
    if group.count == (TargetCount::AnyNumber { minimum: 0 }) {
        let expected = serde_json::json!({
            "op":"return_permanent_targets_to_owner_hand","cards":"$targets",
            "announced_target_count":true,
            "maximum_targets":{"kind":"selected_target_count","schema_version":1}
        });
        let schema = serde_json::json!({
            "categories":["permanent"],"controller_relation":"opponent",
            "count_parameter":{"parameter":"any_number","schema_version":2,"selection":"up_to"},
            "distinct_controllers":true,"retain_controller":true,
            "types_any":["artifact","creature"],"zones":["battlefield"]
        });
        if ctx.current_mode.is_some() || ctx.current_instruction_index != Some(0)
            || ctx.instruction_child_depth != 0
            || !ctx.current_ability.is_some_and(|ability|
                (ability.event.as_str(), ability.active_zone.as_str()) == ("activate", "battlefield")
                    && ability.cost_schema.as_ref().and_then(|cost| cost.get("loyalty_delta"))
                        .and_then(Value::as_i64).is_some()
                    && ability.effects.as_slice() == std::slice::from_ref(&expected)
                    && ability.target_schema.as_ref() == Some(&schema))
            || map != expected.as_object().expect("fixed object")
            || *group != TargetGroup::opposing_artifacts_and_creatures_per_controller()
        {
            return Err(err("per-opponent bounce requires exact distinct-controller loyalty targets"));
        }
        return Ok(Operation::ReturnDistinctOpponentPermanentsToHand);
    }
    let max = match group.count {
        TargetCount::Fixed(max) | TargetCount::UpTo(max) => max,
        TargetCount::Range { minimum, maximum } if minimum <= maximum => maximum,
        other => {
            return Err(err(format!(
                "{OP_RETURN_PERMANENT_TARGETS_TO_OWNER_HAND} requires target group count `Fixed`, `UpTo`, or `Range`, got {other:?}"
            )));
        }
    };
    let maximum = if matches!(group.count, TargetCount::Fixed(_)) { 6 } else { 4 };
    if max == 0 || max > maximum {
        return Err(err(format!(
            "{OP_RETURN_PERMANENT_TARGETS_TO_OWNER_HAND} target group max={max} exceeds its {maximum}-slot cap"
        )));
    }
    if !is_battlefield_permanent_target(&group.requirement) {
        return Err(err(format!(
            "{OP_RETURN_PERMANENT_TARGETS_TO_OWNER_HAND} requires battlefield permanent targets"
        )));
    }
    let spec = ReturnPermanentTargetsSpec::parse_from_map(map)?;
    if spec.source != BounceTargetsSource::AllTargets
        || spec.announced_target_count
        || spec.target_roles
    {
        return Err(err(format!(
            "{OP_RETURN_PERMANENT_TARGETS_TO_OWNER_HAND} ranged target_groups requires plain `cards: \"$targets\"` without announced count or target roles"
        )));
    }
    if spec.max_targets
        != (BounceMaxTargets::Fixed {
            count: u32::from(max),
        })
    {
        return Err(err(format!(
            "{OP_RETURN_PERMANENT_TARGETS_TO_OWNER_HAND} `maximum_targets` ({:?}) does not match target group max={max}",
            spec.max_targets
        )));
    }
    let op = Operation::ReturnToHandTargets {
        targets: (0..max as u8).collect(),
    };
    op.validate()
        .map_err(|e| err(format!("invalid ReturnToHandTargets operation: {}", e.detail)))?;
    Ok(op)
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::lowering::input::{AbilityIR, CardProgram, CardRecord, FaceIR};
    use _np_rules_native::game::artifacts::object_predicate::ObjectPredicate;
    use serde_json::json;

    fn make_ctx(schema_version: u32, event: &str, active_zone: &str) -> (CardRecord, CardProgram) {
        let ability = AbilityIR {
            ability_id: "test:ab".to_string(),
            event: event.to_string(),
            active_zone: active_zone.to_string(),
            destination: (event == "resolve").then(|| "graveyard".to_string()),
            trust_level: "trusted".to_string(),
            capability_dependencies: vec![],
            coverage: vec!["generated_oracle_ir".to_string()],
            effects: vec![],
            provenance: json!({ "face_id": "front" }),
            ..Default::default()
        };
        let record = CardRecord {
            oracle_id: "card".to_string(),
            name: "Test Card".to_string(),
            layout: "normal".to_string(),
            type_line: "Instant".to_string(),
            commander_legal: true,
            ..Default::default()
        };
        let program = CardProgram {
            oracle_id: "card".to_string(),
            oracle_source_hash: "0".repeat(64),
            rulings_source_hash: "0".repeat(64),
            fingerprint: "0".repeat(64),
            trust_level: "trusted".to_string(),
            faces: vec![FaceIR {
                face_id: "front".to_string(),
                type_line: "Instant".to_string(),
                ..Default::default()
            }],
            abilities: vec![ability],
            ..Default::default()
        };
        let _ = schema_version;
        (record, program)
    }

    fn bf_perm() -> TargetRequirement {
        TargetRequirement::Object {
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                ..Default::default()
            },
        }
    }

    fn gy_card() -> TargetRequirement {
        TargetRequirement::AnyGraveyard {
            predicate: ObjectPredicate {
                zones: vec![Zone::Graveyard],
                ..Default::default()
            },
            maximum_mana_value: None,
        }
    }

    #[test]
    fn per_opponent_return_requires_a_retained_controller_choice() {
        let (record, mut program) = make_ctx(6, "activate", "battlefield");
        let schema = json!({
            "categories":["permanent"],"controller_relation":"opponent",
            "count_parameter":{"parameter":"any_number","schema_version":2,"selection":"up_to"},
            "distinct_controllers":true,"retain_controller":true,
            "types_any":["artifact","creature"],"zones":["battlefield"]
        });
        let effect = json!({
            "op":"return_permanent_targets_to_owner_hand","cards":"$targets",
            "announced_target_count":true,
            "maximum_targets":{"kind":"selected_target_count","schema_version":1}
        });
        let ability = &mut program.abilities[0];
        ability.cost_schema = Some(json!({"loyalty_delta":-2}));
        ability.target_schema = Some(schema);
        ability.effects = vec![effect.clone()];
        let lower = |program: &CardProgram| {
            let ability = &program.abilities[0];
            let base = LoweringContext::new(&record, program, 6);
            let ctx = base.for_ability(ability).unwrap().for_instruction(0);
            let groups = crate::lowering::targets::lower_target_groups(
                &ctx, ability.target_schema.as_ref().unwrap(),
            ).unwrap();
            lower_return_permanent_targets_with_group(
                &ctx, effect.as_object().unwrap(), &[], &groups, &mut Vec::new(),
            )
        };
        assert_eq!(lower(&program).unwrap(), Operation::ReturnDistinctOpponentPermanentsToHand);
        program.abilities[0].target_schema.as_mut().unwrap()["retain_controller"] = json!(false);
        assert!(lower(&program).is_err());
    }

    #[test]
    fn fixed_multi_target_parses_and_validates_counterintelligence_and_horses() {
        let (r, p) = make_ctx(6, "resolve", "stack");
        let base = LoweringContext::new(&r, &p, 6);
        let ctx = base
            .for_ability(&p.abilities[0])
            .unwrap()
            .for_instruction(0);

        // Counterintelligence / Horses of the Bruinen (maximum_targets: 2)
        let node2 = json!({
            "op": "return_permanent_targets_to_owner_hand",
            "cards": "$targets",
            "maximum_targets": 2,
        });
        let v2 = lower_return_permanent_targets_spec(
            &ctx,
            node2.as_object().unwrap(),
            &[bf_perm(), bf_perm()],
        )
        .unwrap();
        assert_eq!(v2.spec.max_targets, BounceMaxTargets::Fixed { count: 2 });
        assert_eq!(v2.target_slots, vec![0, 1]);

        // Captivating Gyre (3) & Aether Gale (6)
        let node3 = json!({
            "op": "return_permanent_targets_to_owner_hand",
            "cards": "$targets",
            "maximum_targets": 3,
        });
        assert_eq!(
            lower_return_permanent_targets_spec(
                &ctx,
                node3.as_object().unwrap(),
                &[bf_perm(), bf_perm(), bf_perm()],
            )
            .unwrap()
            .target_slots,
            vec![0, 1, 2]
        );
        let node6 = json!({
            "op": "return_permanent_targets_to_owner_hand",
            "cards": "$targets",
            "maximum_targets": 6,
        });
        assert_eq!(
            lower_return_permanent_targets_spec(
                &ctx,
                node6.as_object().unwrap(),
                &vec![bf_perm(); 6]
            )
            .unwrap()
            .target_slots,
            vec![0, 1, 2, 3, 4, 5]
        );

        // Rejects empty, overflow, non-battlefield, and schema_version < 6
        assert!(
            lower_return_permanent_targets_spec(&ctx, node2.as_object().unwrap(), &[]).is_err()
        );
        assert!(
            lower_return_permanent_targets_spec(
                &ctx,
                node2.as_object().unwrap(),
                &vec![bf_perm(); 3]
            )
            .is_err()
        );
        assert!(
            lower_return_permanent_targets_spec(&ctx, node2.as_object().unwrap(), &[gy_card()])
                .is_err()
        );
        let base_v5 = LoweringContext::new(&r, &p, 5);
        let ctx_v5 = base_v5
            .for_ability(&p.abilities[0])
            .unwrap()
            .for_instruction(0);
        assert!(
            lower_return_permanent_targets_spec(&ctx_v5, node2.as_object().unwrap(), &[bf_perm()])
                .is_err()
        );
    }

    #[test]
    fn dynamic_selected_target_count_scapegoat_parses_and_enforces_announced_flag() {
        let (r, p) = make_ctx(6, "resolve", "stack");
        let base = LoweringContext::new(&r, &p, 6);
        let ctx = base
            .for_ability(&p.abilities[0])
            .unwrap()
            .for_instruction(0);

        let scapegoat = json!({
            "op": "return_permanent_targets_to_owner_hand",
            "cards": "$targets",
            "announced_target_count": true,
            "maximum_targets": { "kind": "selected_target_count", "schema_version": 1 },
        });
        let validated =
            lower_return_permanent_targets_spec(&ctx, scapegoat.as_object().unwrap(), &[bf_perm()])
                .unwrap();
        assert_eq!(
            validated.spec.max_targets,
            BounceMaxTargets::SelectedTargetCount { schema_version: 1 }
        );
        assert!(validated.spec.announced_target_count);

        let missing_flag = json!({
            "op": "return_permanent_targets_to_owner_hand",
            "cards": "$targets",
            "maximum_targets": { "kind": "selected_target_count", "schema_version": 1 },
        });
        assert!(
            lower_return_permanent_targets_spec(
                &ctx,
                missing_flag.as_object().unwrap(),
                &[bf_perm()]
            )
            .is_err()
        );

        let false_flag = json!({
            "op": "return_permanent_targets_to_owner_hand",
            "cards": "$targets",
            "announced_target_count": false,
            "maximum_targets": { "kind": "selected_target_count", "schema_version": 1 },
        });
        assert!(
            lower_return_permanent_targets_spec(
                &ctx,
                false_flag.as_object().unwrap(),
                &[bf_perm()]
            )
            .is_err()
        );

        let bad_sv = json!({
            "op": "return_permanent_targets_to_owner_hand",
            "cards": "$targets",
            "announced_target_count": true,
            "maximum_targets": { "kind": "selected_target_count", "schema_version": 2 },
        });
        assert!(
            lower_return_permanent_targets_spec(&ctx, bad_sv.as_object().unwrap(), &[bf_perm()])
                .is_err()
        );
    }

    #[test]
    fn dynamic_cast_x_effect_amount_parses_and_validates_coefficient() {
        let (r, p) = make_ctx(6, "resolve", "stack");
        let base = LoweringContext::new(&r, &p, 6);
        let ctx = base
            .for_ability(&p.abilities[0])
            .unwrap()
            .for_instruction(0);

        let aether_tide = json!({
            "op": "return_permanent_targets_to_owner_hand",
            "cards": "$targets",
            "announced_target_count": true,
            "maximum_targets": {
                "kind": "cast_x_effect_amount",
                "coefficient": 1,
                "schema_version": 1,
            },
        });
        let validated = lower_return_permanent_targets_spec(
            &ctx,
            aether_tide.as_object().unwrap(),
            &[bf_perm()],
        )
        .unwrap();
        assert_eq!(
            validated.spec.max_targets,
            BounceMaxTargets::CastXEffectAmount {
                coefficient: 1,
                schema_version: 1,
            }
        );

        let zero_coeff = json!({
            "op": "return_permanent_targets_to_owner_hand",
            "cards": "$targets",
            "announced_target_count": true,
            "maximum_targets": {
                "kind": "cast_x_effect_amount",
                "coefficient": 0,
                "schema_version": 1,
            },
        });
        assert!(
            lower_return_permanent_targets_spec(
                &ctx,
                zero_coeff.as_object().unwrap(),
                &[bf_perm()]
            )
            .is_err()
        );

        let neg_coeff = json!({
            "op": "return_permanent_targets_to_owner_hand",
            "cards": "$targets",
            "announced_target_count": true,
            "maximum_targets": {
                "kind": "cast_x_effect_amount",
                "coefficient": -1,
                "schema_version": 1,
            },
        });
        assert!(
            lower_return_permanent_targets_spec(&ctx, neg_coeff.as_object().unwrap(), &[bf_perm()])
                .is_err()
        );
    }

    #[test]
    fn target_roles_aether_tradewinds_requires_exact_role_slot_count() {
        let (r, p) = make_ctx(6, "resolve", "stack");
        let base = LoweringContext::new(&r, &p, 6);
        let ctx = base
            .for_ability(&p.abilities[0])
            .unwrap()
            .for_instruction(0);

        let tradewinds = json!({
            "op": "return_permanent_targets_to_owner_hand",
            "cards": "$targets",
            "maximum_targets": 2,
            "target_roles": true,
        });
        let validated = lower_return_permanent_targets_spec(
            &ctx,
            tradewinds.as_object().unwrap(),
            &[bf_perm(), bf_perm()],
        )
        .unwrap();
        assert!(validated.spec.target_roles);
        assert_eq!(validated.target_slots, vec![0, 1]);

        // Must reject partial role count (dropping a role slot is forbidden)
        assert!(
            lower_return_permanent_targets_spec(
                &ctx,
                tradewinds.as_object().unwrap(),
                &[bf_perm()]
            )
            .is_err()
        );

        // Must reject combining target_roles with announced_target_count
        let combined = json!({
            "op": "return_permanent_targets_to_owner_hand",
            "cards": "$targets",
            "maximum_targets": 2,
            "target_roles": true,
            "announced_target_count": true,
        });
        assert!(
            lower_return_permanent_targets_spec(
                &ctx,
                combined.as_object().unwrap(),
                &[bf_perm(), bf_perm()],
            )
            .is_err()
        );
    }

    #[test]
    fn target_group_karns_temporal_sundering_and_single_fallback_fail_closed() {
        let (r, p) = make_ctx(6, "resolve", "stack");
        let base = LoweringContext::new(&r, &p, 6);
        let ctx = base
            .for_ability(&p.abilities[0])
            .unwrap()
            .for_instruction(0);
        let mut d = Vec::new();

        // Karn's Temporal Sundering: clause_1 is nonland permanent, clause_0 is player
        let karn = json!({
            "op": "return_permanent_targets_to_owner_hand",
            "cards": "$target_group.clause_1",
            "maximum_targets": 1,
        });
        let validated =
            lower_return_permanent_target_group(&ctx, karn.as_object().unwrap(), &[bf_perm()])
                .unwrap();
        assert_eq!(
            validated.spec.source,
            BounceTargetsSource::TargetGroup {
                group_id: "clause_1".to_string(),
            }
        );
        assert_eq!(validated.target_slots, vec![0]);

        // Player target (clause_0) must be rejected
        assert!(
            lower_return_permanent_target_group(
                &ctx,
                karn.as_object().unwrap(),
                &[TargetRequirement::Player],
            )
            .is_err()
        );

        // Compatibility helper: single $targets works; fixed 2..=4 emits ReturnToHandTargets;
        // partial, > 4, group, roles, and announced/dynamic fail closed.
        let single = json!({
            "op": "return_permanent_targets_to_owner_hand",
            "cards": "$targets",
            "maximum_targets": 1,
        });
        assert_eq!(
            lower_return_permanent_targets_to_hand_if_single(
                &ctx,
                single.as_object().unwrap(),
                &[bf_perm()],
                &mut d,
            )
            .unwrap(),
            Operation::ReturnToHand { target: 0 }
        );
        let multi2 = json!({
            "op": "return_permanent_targets_to_owner_hand",
            "cards": "$targets",
            "maximum_targets": 2,
        });
        assert_eq!(
            lower_return_permanent_targets_to_hand_if_single(
                &ctx,
                multi2.as_object().unwrap(),
                &[bf_perm(), bf_perm()],
                &mut d,
            )
            .unwrap(),
            Operation::ReturnToHandTargets {
                targets: vec![0, 1]
            }
        );
        let multi3 = json!({
            "op": "return_permanent_targets_to_owner_hand",
            "cards": "$targets",
            "maximum_targets": 3,
        });
        assert_eq!(
            lower_return_permanent_targets_to_hand_if_single(
                &ctx,
                multi3.as_object().unwrap(),
                &[bf_perm(), bf_perm(), bf_perm()],
                &mut d,
            )
            .unwrap(),
            Operation::ReturnToHandTargets {
                targets: vec![0, 1, 2]
            }
        );
        let multi4 = json!({
            "op": "return_permanent_targets_to_owner_hand",
            "cards": "$targets",
            "maximum_targets": 4,
        });
        assert_eq!(
            lower_return_permanent_targets_to_hand_if_single(
                &ctx,
                multi4.as_object().unwrap(),
                &vec![bf_perm(); 4],
                &mut d,
            )
            .unwrap(),
            Operation::ReturnToHandTargets {
                targets: vec![0, 1, 2, 3]
            }
        );
        // Partial flat slots fail closed (avoid silent slot drop)
        assert!(
            lower_return_permanent_targets_to_hand_if_single(
                &ctx,
                multi2.as_object().unwrap(),
                &[bf_perm()],
                &mut d,
            )
            .is_err()
        );
        // > 4 targets fail closed
        let multi6 = json!({
            "op": "return_permanent_targets_to_owner_hand",
            "cards": "$targets",
            "maximum_targets": 6,
        });
        assert!(
            lower_return_permanent_targets_to_hand_if_single(
                &ctx,
                multi6.as_object().unwrap(),
                &vec![bf_perm(); 6],
                &mut d,
            )
            .is_err()
        );
        // target_roles with exact 2..=4 slots lowers losslessly to ReturnToHandTargets;
        // announced_target_count and $target_group.* fail closed.
        let roles = json!({
            "op": "return_permanent_targets_to_owner_hand",
            "cards": "$targets",
            "maximum_targets": 2,
            "target_roles": true,
        });
        assert_eq!(
            lower_return_permanent_targets_to_hand_if_single(
                &ctx,
                roles.as_object().unwrap(),
                &[bf_perm(), bf_perm()],
                &mut d,
            )
            .unwrap(),
            Operation::ReturnToHandTargets {
                targets: vec![0, 1]
            }
        );
        let announced = json!({
            "op": "return_permanent_targets_to_owner_hand",
            "cards": "$targets",
            "announced_target_count": true,
            "maximum_targets": { "kind": "selected_target_count", "schema_version": 1 },
        });
        assert!(
            lower_return_permanent_targets_to_hand_if_single(
                &ctx,
                announced.as_object().unwrap(),
                &[bf_perm()],
                &mut d,
            )
            .is_err()
        );
        assert!(
            lower_return_permanent_targets_to_hand_if_single(
                &ctx,
                karn.as_object().unwrap(),
                &[bf_perm()],
                &mut d,
            )
            .is_err()
        );
    }

    #[test]
    fn ranged_bounce_detects_direct_and_optional_clauses_without_flattening() {
        let schema = json!({"categories":["permanent"],"types_any":["creature"],"up_to":2,"zones":["battlefield"]});
        let bounce = json!({"op":"return_permanent_targets_to_owner_hand","cards":"$targets","maximum_targets":2});
        assert!(requires_ranged_bounce_group(&schema, std::slice::from_ref(&bounce)));
        let mut optional = json!({"op":"offer_optional_effect","player":"$controller","effects":[bounce]});
        assert!(requires_ranged_bounce_group(&schema, std::slice::from_ref(&optional)));
        let (rec, prog) = make_ctx(6, "permanent.enter.self", "battlefield");
        let ctx = LoweringContext::new(&rec, &prog, 6).for_ability(&prog.abilities[0]).unwrap();
        use _np_rules_native::game::artifacts::action_targets::TargetGroupId;
        let groups = [TargetGroup::new(TargetGroupId(0), TargetRequirement::Creature, TargetCount::up_to(2))];
        assert!(matches!(
            try_lower_optional_group_bounce(&ctx, optional.as_object().unwrap(), &[], &groups, &mut Vec::new()).unwrap(),
            Some(Operation::OptionalControlled { optional })
                if optional.body == [Operation::ReturnToHandTargets { targets: vec![0, 1] }]
        ));
        optional["player"] = json!("$target.0");
        assert!(try_lower_optional_group_bounce(&ctx, optional.as_object().unwrap(), &[], &groups, &mut Vec::new()).is_err());
        optional["effects"][0]["maximum_targets"] = json!(3);
        assert!(!requires_ranged_bounce_group(&schema, &[optional]));
    }

    #[test]
    fn lowers_ranged_target_group_bounce_and_enforces_four_slot_cap() {
        use _np_rules_native::game::artifacts::action_targets::TargetGroupId;

        let (r, p) = make_ctx(6, "resolve", "stack");
        let base = LoweringContext::new(&r, &p, 6);
        let ctx = base
            .for_ability(&p.abilities[0])
            .unwrap()
            .for_instruction(0);
        let mut d = Vec::new();
        let make_group = |count: TargetCount| TargetGroup {
            id: TargetGroupId(0),
            requirement: bf_perm(),
            count,
            division: None,
            division_spec: None,
            distinct_controllers: false,
            same_owner: false,
            globally_distinct: false,
            different_from_groups: Vec::new(),
            same_player_group: None,
            shared_permanent_type_group: None,
            activation_opponent_comparison: None,
        };

        let node2 = json!({
            "op": "return_permanent_targets_to_owner_hand",
            "cards": "$targets",
            "maximum_targets": 2,
        });
        assert_eq!(
            lower_return_permanent_targets_with_group(
                &ctx,
                node2.as_object().unwrap(),
                &[],
                &[make_group(TargetCount::UpTo(2))],
                &mut d,
            )
            .unwrap(),
            Operation::ReturnToHandTargets {
                targets: vec![0, 1]
            }
        );

        let node4 = json!({
            "op": "return_permanent_targets_to_owner_hand",
            "cards": "$targets",
            "maximum_targets": 4,
        });
        assert_eq!(
            lower_return_permanent_targets_with_group(
                &ctx,
                node4.as_object().unwrap(),
                &[],
                &[make_group(TargetCount::Range {
                    minimum: 1,
                    maximum: 4
                })],
                &mut d,
            )
            .unwrap(),
            Operation::ReturnToHandTargets {
                targets: vec![0, 1, 2, 3]
            }
        );

        let node5 = json!({
            "op": "return_permanent_targets_to_owner_hand",
            "cards": "$targets",
            "maximum_targets": 5,
        });
        assert!(
            lower_return_permanent_targets_with_group(
                &ctx,
                node5.as_object().unwrap(),
                &[],
                &[make_group(TargetCount::UpTo(5))],
                &mut d,
            )
            .is_err()
        );

        assert!(
            lower_return_permanent_targets_with_group(
                &ctx,
                node2.as_object().unwrap(),
                &[],
                &[make_group(TargetCount::UpTo(3))],
                &mut d,
            )
            .is_err()
        );
        // Run Away Together shape: Fixed(2) within 1..=4 cap
        assert_eq!(
            lower_return_permanent_targets_with_group(
                &ctx,
                node2.as_object().unwrap(),
                &[],
                &[make_group(TargetCount::Fixed(2))],
                &mut d,
            )
            .unwrap(),
            Operation::ReturnToHandTargets {
                targets: vec![0, 1]
            }
        );

        // Baral's Expertise shape: UpTo(3) within 1..=4 cap
        let node3 = json!({
            "op": "return_permanent_targets_to_owner_hand",
            "cards": "$targets",
            "maximum_targets": 3,
        });
        assert_eq!(
            lower_return_permanent_targets_with_group(
                &ctx,
                node3.as_object().unwrap(),
                &[],
                &[make_group(TargetCount::UpTo(3))],
                &mut d,
            )
            .unwrap(),
            Operation::ReturnToHandTargets {
                targets: vec![0, 1, 2]
            }
        );

        // Ranged groups larger than four stay closed, while an exact group
        // keeps all six different announced objects.
        assert!(
            lower_return_permanent_targets_with_group(
                &ctx,
                node5.as_object().unwrap(),
                &[],
                &[make_group(TargetCount::UpTo(5))],
                &mut d,
            )
            .is_err()
        );
        let node6 = json!({
            "op": "return_permanent_targets_to_owner_hand",
            "cards": "$targets",
            "maximum_targets": 6,
        });
        assert!(
            lower_return_permanent_targets_with_group(
                &ctx,
                node6.as_object().unwrap(),
                &[],
                &[make_group(TargetCount::UpTo(6))],
                &mut d,
            )
            .is_err()
        );

        assert_eq!(
            lower_return_permanent_targets_with_group(
                &ctx,
                node6.as_object().unwrap(),
                &[],
                &[make_group(TargetCount::Fixed(6))],
                &mut d,
            ).unwrap(),
            Operation::ReturnToHandTargets { targets: vec![0, 1, 2, 3, 4, 5] }
        );

        // Variable counts stay fail-closed
        assert!(
            lower_return_permanent_targets_with_group(
                &ctx,
                node2.as_object().unwrap(),
                &[],
                &[make_group(TargetCount::AnyNumber { minimum: 0 })],
                &mut d,
            )
            .is_err()
        );
        assert!(
            lower_return_permanent_targets_with_group(
                &ctx,
                node2.as_object().unwrap(),
                &[],
                &[make_group(TargetCount::AnnouncedX {
                    minimum: 0,
                    coefficient: 1,
                    up_to: false,
                })],
                &mut d,
            )
            .is_err()
        );
        assert!(
            lower_return_permanent_targets_with_group(
                &ctx,
                node2.as_object().unwrap(),
                &[bf_perm()],
                &[make_group(TargetCount::UpTo(2))],
                &mut d,
            )
            .is_err()
        );
    }
}
