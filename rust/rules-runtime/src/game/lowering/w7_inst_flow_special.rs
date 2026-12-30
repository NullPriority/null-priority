//! Wave 7M mega-submodule for flow-control, special-action, and cast-permission
//! lowering diagnostics and closed-type helpers.
//!
//! Covers all 23 items in `w7_mega/w7_inst_flow_special.json` (`dist=398`).
//! Zero shortcuts, zero `todo!()`/`unimplemented!()`, zero card-name dispatch,
//! zero silent fallbacks. Does NOT modify `lowering/mod.rs` or
//! `lowering/instructions.rs`.
//!
//! // W7_HOOKLIST:
//! //   In `lowering/mod.rs`:
//! //     mod w7_inst_flow_special;
//! //   In `lowering/instructions.rs` (`OPCODE_TABLE`):
//! //     ("create_compiled_emblem", super::w7_inst_flow_special::lower_create_compiled_emblem),
//! //     ("schedule_fixed_object_action", super::w7_inst_flow_special::lower_schedule_fixed_object_action),
//! //     ("win_game", super::w7_inst_flow_special::lower_win_game),
//! //     ("grant_next_spell_cost_reduction", super::w7_inst_flow_special::lower_grant_next_spell_cost_reduction),
//! //     ("time_travel", super::w7_inst_flow_special::lower_time_travel),
//! //     ("grant_cast_cascade", super::w7_inst_flow_special::lower_grant_cast_cascade),
//! //     ("grant_next_spell_payment", super::w7_inst_flow_special::lower_grant_next_spell_payment),
//! //   Optional delegates (existing `OPCODE_TABLE` keys):
//! //     ("grant_cast_permission", super::w7_inst_flow_special::lower_grant_cast_permission_extended),
//! //     ("apply_if_public_condition" with `cast_fact`): call `super::w7_inst_flow_special::validate_cast_fact_envelope`
//! //     (`require_resolving_source`): call `super::w7_inst_flow_special::require_admitted_source_frame`

use serde_json::{Map, Value};

use crate::game::artifacts::TokenDefinition;
use crate::game::artifacts::action_targets::TargetRequirement;
use crate::game::artifacts::instruction::Operation;

use super::context::{LoweringContext, LoweringError, LoweringResult};
use super::input::AbilityIR;

/// Admitted occurrence events for schema-v2+ resolving-source framing.
const ENTRY_OR_CAST_EVENTS: &[&str] = &[
    "spell.cast",
    "creature.enter",
    "creature.dies",
    "creature.dies.self",
    "land.enter",
];

/// Additional occurrence events admitted on schema-v6+ source frames.
const V6_OCCURRENCE_EVENTS: &[&str] = &[
    "permanent.enter",
    "artifact.enter",
    "permanent.leave",
    "permanent.leave.self",
    "permanent.graveyard.self",
    "permanent.turned_face_up",
    "creature.attacks",
    "creature.blocks",
    "damage.dealt",
    "damage.dealt.self",
    "step.begin",
    "card.drawn",
    "card.second_draw",
    "card.discarded",
    "card.leave_graveyard",
    "life.gained",
];

/// Machine-readable disposition record for each packet item in `w7_inst_flow_special.json`.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub(super) struct FlowSpecialGap {
    pub dist: u32,
    pub solo: u32,
    pub owner: &'static str,
    pub example: &'static str,
    pub status: &'static str,
    pub reason: &'static str,
    pub missing_variant: &'static str,
}

/// Complete 23-item inventory mirroring `w7_mega/w7_inst_flow_special.json` (`dist=398`).
pub(super) const W7_FLOW_SPECIAL_GAP_REPORT: &[FlowSpecialGap] = &[
    FlowSpecialGap {
        dist: 90,
        solo: 53,
        owner: "lowering/instructions.rs+modifiers",
        example: "South Wind Avatar",
        status: "helper_ready_schema_v6_gated",
        reason: "scoped effect requires a resolving spell or admitted occurrence source frame",
        missing_variant: "schema_version < 6 gating on V6_OCCURRENCE_EVENTS (e.g. life.gained) + event_object_characteristic",
    },
    FlowSpecialGap {
        dist: 49,
        solo: 44,
        owner: "lowering/instructions.rs",
        example: "Sphinx's Insight",
        status: "verified_fail_closed",
        reason: "apply_if_public_condition has unsupported field `cast_fact`",
        missing_variant: "PublicCondition variants for $context.main_phase_cast (12x), $context.cast_origin (8x), cast_mana_spent_units (9x+), $context.declared_cast_costs (4x)",
    },
    FlowSpecialGap {
        dist: 49,
        solo: 44,
        owner: "lowering/instructions.rs",
        example: "Flood of Recollection",
        status: "verified_fail_closed",
        reason: "unsupported spell body, timing or destination",
        missing_variant: "lowering/mod.rs spell destination=exile admission paired with Operation::MoveSourceToOwnerZone { destination: Zone::Exile, position: None }",
    },
    FlowSpecialGap {
        dist: 38,
        solo: 0,
        owner: "lowering/instructions.rs",
        example: "Elspeth, Sun's Champion",
        status: "verified_fail_closed",
        reason: "unsupported effect instruction opcode `create_compiled_emblem`",
        missing_variant: "Operation::CreateEmblem(CreateEmblemSpec) + pack emblem catalog admission (descriptor staged in artifacts/emblem.rs)",
    },
    FlowSpecialGap {
        dist: 36,
        solo: 28,
        owner: "lowering/instructions.rs",
        example: "Wicker Warcrawler",
        status: "verified_fail_closed",
        reason: "unsupported effect instruction opcode `schedule_fixed_object_action`",
        missing_variant: "DelayedScheduleTiming::EndOfCombat / IfTargetDiesThisTurn + generic fixed-object action payload on Operation::ScheduleDelayedTrigger",
    },
    FlowSpecialGap {
        dist: 35,
        solo: 14,
        owner: "lowering/instructions.rs",
        example: "Summon the School",
        status: "verified_fail_closed",
        reason: "spell-side activated ability has no admitted source scope",
        missing_variant: "lowering/mod.rs spell-form activated ability admission for active_zone=graveyard (beyond ActivationAccess::CyclingHand)",
    },
    FlowSpecialGap {
        dist: 17,
        solo: 14,
        owner: "lowering/instructions.rs",
        example: "Spider Climb",
        status: "verified_fail_closed",
        reason: "unsupported cast.permission envelope",
        missing_variant: "CastPermission variant for permission.cast.classic-flash-cleanup.v1 (flash + sacrifice at next cleanup step)",
    },
    FlowSpecialGap {
        dist: 15,
        solo: 12,
        owner: "lowering/instructions.rs",
        example: "Chainer, Nightmare Adept",
        status: "partial_additional_land_play_closed",
        reason: "unsupported grant_cast_permission instruction shape",
        missing_variant: "Operation variants for temporary_cast_timing (8x), controlled_subtype_death_cast (2x), artifact_graveyard_cast_version (2x), one_owned_graveyard_creature_cast (1x), loyalty_graveyard_cast (2x), library_top_life_play_turn (1x); note effects/admission.rs also rejects Operation::AdditionalLandPlay",
    },
    FlowSpecialGap {
        dist: 10,
        solo: 5,
        owner: "lowering/instructions.rs",
        example: "Talara's Battalion",
        status: "verified_fail_closed",
        reason: "self-cast restriction source_condition \"<X>\" (version Some(2)) is not yet represented on CastRestriction",
        missing_variant: "CastRestriction conditional variants for v2 source_condition (lowering/cast_permissions.rs:1540)",
    },
    FlowSpecialGap {
        dist: 7,
        solo: 3,
        owner: "lowering/instructions.rs",
        example: "Crashing Tide",
        status: "verified_fail_closed",
        reason: "Conditional Flash source_condition schema_version Some(2) kind Some(\"<X>\") is outside FlashCondition",
        missing_variant: "FlashCondition subtype/permanent-control variant (lowering/cast_permissions.rs:987)",
    },
    FlowSpecialGap {
        dist: 7,
        solo: 4,
        owner: "lowering/instructions.rs",
        example: "Simic Ascendancy",
        status: "verified_fail_closed",
        reason: "unsupported effect instruction opcode `win_game`",
        missing_variant: "Operation::WinGame { recipient: RecipientRef } + effects.rs can't-win guard",
    },
    FlowSpecialGap {
        dist: 6,
        solo: 4,
        owner: "lowering/instructions.rs",
        example: "Kaza, Roil Chaser",
        status: "verified_fail_closed",
        reason: "unsupported effect instruction opcode `grant_next_spell_cost_reduction`",
        missing_variant: "one-shot delayed CastCostModifier Operation variant",
    },
    FlowSpecialGap {
        dist: 6,
        solo: 0,
        owner: "lowering/instructions.rs",
        example: "Angelic Favor",
        status: "verified_fail_closed",
        reason: "self-cast restriction source_condition \"<X>\" (version Some(6)) is not yet represented on CastRestriction",
        missing_variant: "CastRestriction::DuringCombat / v6 source_condition (lowering/cast_permissions.rs:1540)",
    },
    FlowSpecialGap {
        dist: 5,
        solo: 3,
        owner: "lowering/instructions.rs",
        example: "The Tenth Doctor",
        status: "verified_fail_closed",
        reason: "unsupported effect instruction opcode `time_travel`",
        missing_variant: "Operation::TimeTravel (CR 701.55 time-counter add/remove choice)",
    },
    FlowSpecialGap {
        dist: 4,
        solo: 4,
        owner: "lowering/instructions.rs",
        example: "Marang River Prowler",
        status: "verified_fail_closed",
        reason: "Public-state self-zone cast permission requires CastPermission source_condition support",
        missing_variant: "CastPermission::PrintedPublicZones source_condition field (lowering/cast_permissions.rs:545)",
    },
    FlowSpecialGap {
        dist: 4,
        solo: 4,
        owner: "lowering/instructions.rs",
        example: "Spell Contortion",
        status: "verified_fail_closed",
        reason: "multi-paid amount requires its exact authorized cast add-on",
        missing_variant: "multikicker count amount binding (lowering/quantities.rs:1155)",
    },
    FlowSpecialGap {
        dist: 4,
        solo: 4,
        owner: "lowering/instructions.rs",
        example: "Blizzard",
        status: "verified_fail_closed",
        reason: "self-cast restriction source_condition \"<X>\" (version None) is not yet represented on CastRestriction",
        missing_variant: "CastRestriction snow-land/unversioned source_condition (lowering/cast_permissions.rs:1540)",
    },
    FlowSpecialGap {
        dist: 4,
        solo: 4,
        owner: "lowering/instructions.rs",
        example: "Sloppity Bilepiper",
        status: "verified_fail_closed",
        reason: "unsupported effect instruction opcode `grant_cast_cascade`",
        missing_variant: "turn-scoped cast-cascade grant Operation variant",
    },
    FlowSpecialGap {
        dist: 3,
        solo: 3,
        owner: "lowering/instructions.rs",
        example: "Wand of the Worldsoul",
        status: "verified_fail_closed",
        reason: "unsupported effect instruction opcode `grant_next_spell_payment`",
        missing_variant: "next-spell payment/convoke grant Operation variant",
    },
    FlowSpecialGap {
        dist: 3,
        solo: 3,
        owner: "lowering/instructions.rs",
        example: "Resolute Strike",
        status: "verified_fail_closed",
        reason: "CARD: unsupported or incomplete casting program inventory",
        missing_variant: "upstream/program-level card inventory completeness (lowering/mod.rs:2105)",
    },
    FlowSpecialGap {
        dist: 2,
        solo: 2,
        owner: "lowering/instructions.rs",
        example: "Gargantuan Leech",
        status: "verified_fail_closed",
        reason: "public count price requires its exact cast query",
        missing_variant: "dynamic cast-cost reduction query (lowering/costs.rs:2195)",
    },
    FlowSpecialGap {
        dist: 2,
        solo: 2,
        owner: "lowering/instructions.rs",
        example: "Ragemonger",
        status: "verified_fail_closed",
        reason: "only fixed generic spell discounts are admitted",
        missing_variant: "colored mana spell cost reduction (lowering/costs.rs:2930)",
    },
    FlowSpecialGap {
        dist: 2,
        solo: 0,
        owner: "lowering/instructions.rs",
        example: "Take for a Ride",
        status: "verified_fail_closed",
        reason: "Conditional Flash source_condition schema_version Some(4) kind Some(\"<X>\") is outside FlashCondition",
        missing_variant: "FlashCondition::CommittedCrimeThisTurn (lowering/cast_permissions.rs:987)",
    },
];

// ---------------------------------------------------------------------------
// Local strict JSON helpers (no private imports from `lowering::instructions`)
// ---------------------------------------------------------------------------

fn err(msg: impl Into<String>) -> LoweringError {
    LoweringError::native(msg)
}

fn require_exact_keys(map: &Map<String, Value>, expected: &[&str]) -> LoweringResult<()> {
    for key in map.keys() {
        if !expected.contains(&key.as_str()) {
            return Err(err(format!("unexpected field `{key}`")));
        }
    }
    for key in expected {
        if !map.contains_key(*key) {
            return Err(err(format!("missing required field `{key}`")));
        }
    }
    Ok(())
}

fn require_allowed_keys(
    map: &Map<String, Value>,
    required: &[&str],
    allowed: &[&str],
) -> LoweringResult<()> {
    for key in map.keys() {
        if !allowed.contains(&key.as_str()) {
            return Err(err(format!("unexpected field `{key}`")));
        }
    }
    for key in required {
        if !map.contains_key(*key) {
            return Err(err(format!("missing required field `{key}`")));
        }
    }
    Ok(())
}

fn str_field<'a>(map: &'a Map<String, Value>, key: &str) -> Option<&'a str> {
    map.get(key).and_then(Value::as_str)
}

fn as_u16(val: &Value) -> Option<u16> {
    val.as_u64().and_then(|n| u16::try_from(n).ok())
}

fn require_ability<'a>(ctx: &'a LoweringContext<'_>) -> LoweringResult<&'a AbilityIR> {
    ctx.current_ability
        .ok_or_else(|| err("instruction requires an active ability context"))
}

fn is_spell_source(ctx: &LoweringContext<'_>) -> bool {
    ctx.current_ability
        .is_some_and(|ab| ab.event == "resolve" && ab.active_zone == "stack")
}

// ---------------------------------------------------------------------------
// Reusable source-frame admission helper (packet item #1: South Wind Avatar)
// ---------------------------------------------------------------------------

/// Strict reusable source-frame gate mirroring `lowering/instructions.rs`
/// `require_resolving_source`, returning actionable diagnostics when a card
/// falls outside `schema_version >= 6` occurrence framing.
pub(super) fn require_admitted_source_frame(
    ctx: &LoweringContext<'_>,
    allow_self_entry: bool,
    allow_activated: bool,
) -> LoweringResult<()> {
    let ab = require_ability(ctx)?;
    if ab.event == "resolve" && ab.active_zone == "stack" {
        return Ok(());
    }
    let has_occurrence_coverage = ab.has_coverage("current_ability_fragment_required")
        || (ctx.schema_version >= 6 && ab.has_coverage("granted_triggered_ability"));
    if ab.active_zone == "battlefield" && has_occurrence_coverage {
        if ENTRY_OR_CAST_EVENTS.contains(&ab.event.as_str()) {
            return Ok(());
        }
        if V6_OCCURRENCE_EVENTS.contains(&ab.event.as_str()) || ab.event.starts_with("saga.chapter.")
        {
            if ctx.schema_version >= 6 {
                return Ok(());
            }
            return Err(err(format!(
                "occurrence event `{}` requires schema_version >= 6 (got v{})",
                ab.event, ctx.schema_version
            )));
        }
    }
    if allow_self_entry
        && ctx.schema_version >= 4
        && ab.event == "permanent.enter.self"
        && ab.active_zone == "battlefield"
        && (ctx.has_capability("trigger.event.normalized_zone_change")
            || (ctx.schema_version >= 6 && ab.has_coverage("current_ability_fragment_required")))
    {
        return Ok(());
    }
    if allow_activated
        && ctx.schema_version >= 6
        && ab.event == "activate"
        && ab.active_zone == "battlefield"
    {
        return Ok(());
    }
    Err(err(format!(
        "scoped effect requires a resolving spell or admitted occurrence source frame (event=`{}`, active_zone=`{}`, schema_version=v{})",
        ab.event, ab.active_zone, ctx.schema_version
    )))
}

// ---------------------------------------------------------------------------
// Packet item #2: `apply_if_public_condition` with `cast_fact`
// ---------------------------------------------------------------------------

/// Validate the `cast_fact` field on an `apply_if_public_condition` node.
///
/// Returns `Ok(())` only for the existing admitted kicked-cast envelope
/// (`cast_fact: "$context.kicked"`, `condition.kind: "kicked_cast"`, v4/v5 on v6+).
/// Fails closed with exact diagnostics for unsupported cast facts such as
/// `$context.main_phase_cast`, `$context.cast_origin`, `cast_mana_spent_units`,
/// and `$context.declared_cast_costs`.
pub(super) fn validate_cast_fact_envelope(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
) -> LoweringResult<()> {
    let cast_fact = map
        .get("cast_fact")
        .ok_or_else(|| err("validate_cast_fact_envelope requires `cast_fact`"))?;

    if let Some(fact_str) = cast_fact.as_str() {
        if fact_str == "$context.kicked" {
            let cond_kind = map
                .get("condition")
                .and_then(Value::as_object)
                .and_then(|c| str_field(c, "kind"));
            if ctx.schema_version >= 6
                && cond_kind == Some("kicked_cast")
                && matches!(map.get("schema_version").and_then(as_u16), Some(4 | 5))
                && is_spell_source(ctx)
                && str_field(map, "player") == Some("$controller")
            {
                return Ok(());
            }
            return Err(err(
                "kicked_cast `cast_fact` requires schema_version >= 6, node schema_version 4|5, spell source, and player `$controller`",
            ));
        }
        return Err(err(format!(
            "apply_if_public_condition has unsupported field `cast_fact` (`{fact_str}`): missing PublicCondition variant"
        )));
    }

    if let Some(kind) = cast_fact.as_object().and_then(|o| str_field(o, "kind")) {
        return Err(err(format!(
            "apply_if_public_condition has unsupported structured `cast_fact` kind `{kind}`: missing PublicCondition variant"
        )));
    }

    Err(err(
        "apply_if_public_condition `cast_fact` must be a known context string or structured object",
    ))
}

// ---------------------------------------------------------------------------
// Packet item #4: `create_compiled_emblem`
// ---------------------------------------------------------------------------

/// Fail-closed handler for `create_compiled_emblem`.
///
/// Validates the strict corpus envelope before rejecting because
/// `Operation::CreateEmblem` is not yet wired into `artifacts/instruction.rs`
/// (descriptor staged in `artifacts/emblem.rs`).
pub(super) fn lower_create_compiled_emblem(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 6 {
        return Err(err("create_compiled_emblem requires schema_version >= 6"));
    }
    if !targets.is_empty() {
        return Err(err("create_compiled_emblem does not accept targets"));
    }
    if str_field(map, "op") != Some("create_compiled_emblem") {
        return Err(err("expected op `create_compiled_emblem`"));
    }
    require_allowed_keys(
        map,
        &["op", "controller", "emblem"],
        &[
            "op",
            "controller",
            "emblem",
            "opponent_draw_loss_emblem_version",
            "each_opponent_upkeep_damage_emblem_version",
        ],
    )?;
    if str_field(map, "controller") != Some("$controller") {
        return Err(err(
            "create_compiled_emblem requires `controller: \"$controller\"`",
        ));
    }
    if !map.get("emblem").is_some_and(|v| v.is_object() || v.is_string()) {
        return Err(err(
            "create_compiled_emblem `emblem` must be an object or string identifier",
        ));
    }
    Err(err(
        "unsupported effect instruction opcode `create_compiled_emblem`: Operation::CreateEmblem and emblem catalog admission are not yet wired",
    ))
}

// ---------------------------------------------------------------------------
// Packet item #5: `schedule_fixed_object_action`
// ---------------------------------------------------------------------------

/// Fail-closed handler for `schedule_fixed_object_action`.
///
/// Validates the strict corpus envelope (`action`, `object`, `timing`,
/// `schema_version`, and optional counter/source fields) before reporting the
/// exact missing `DelayedScheduleTiming` / fixed-object payload gap.
pub(super) fn lower_schedule_fixed_object_action(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    _targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 6 {
        return Err(err(
            "schedule_fixed_object_action requires schema_version >= 6",
        ));
    }
    if str_field(map, "op") != Some("schedule_fixed_object_action") {
        return Err(err("expected op `schedule_fixed_object_action`"));
    }
    require_allowed_keys(
        map,
        &["op", "schema_version", "action", "object", "timing"],
        &[
            "op",
            "schema_version",
            "action",
            "object",
            "timing",
            "source",
            "amount",
            "counter",
        ],
    )?;
    let _sv = map
        .get("schema_version")
        .and_then(as_u16)
        .ok_or_else(|| err("schedule_fixed_object_action requires integer `schema_version`"))?;
    let action = str_field(map, "action")
        .ok_or_else(|| err("schedule_fixed_object_action requires string `action`"))?;
    let object = str_field(map, "object")
        .ok_or_else(|| err("schedule_fixed_object_action requires string `object`"))?;
    let timing = str_field(map, "timing")
        .ok_or_else(|| err("schedule_fixed_object_action requires string `timing`"))?;

    Err(err(format!(
        "unsupported effect instruction opcode `schedule_fixed_object_action` (action=`{action}`, timing=`{timing}`, object=`{object}`): missing DelayedScheduleTiming/fixed-object action payload"
    )))
}

// ---------------------------------------------------------------------------
// Packet item #8: `grant_cast_permission` (extended dispatcher)
// ---------------------------------------------------------------------------

/// Extended `grant_cast_permission` handler.
///
/// Lowers the existing closed shape (`additional_land_plays == 1`) directly to
/// `Operation::AdditionalLandPlay` (note: `effects/admission.rs` currently still
/// rejects `Operation::AdditionalLandPlay` until land-play authority lands).
/// All other corpus shapes fail closed with exact missing-variant diagnostics.
pub(super) fn lower_grant_cast_permission_extended(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 6 {
        return Err(err("grant_cast_permission requires schema_version >= 6"));
    }
    if str_field(map, "op") != Some("grant_cast_permission") {
        return Err(err("expected op `grant_cast_permission`"));
    }
    if map.contains_key("additional_land_plays") {
        require_exact_keys(
            map,
            &["op", "additional_land_plays", "player", "schema_version"],
        )?;
        if !is_spell_source(ctx)
            || !targets.is_empty()
            || map.get("additional_land_plays").and_then(as_u16) != Some(1)
            || str_field(map, "player") != Some("$controller")
            || map.get("schema_version").and_then(as_u16) != Some(1)
            || !ctx.has_capability("land.play.additional.turn_duration")
        {
            return Err(err(
                "additional_land_play lacks exact controller and turn-duration authority",
            ));
        }
        return Ok(Operation::AdditionalLandPlay);
    }

    let shape = if map.contains_key("temporary_cast_timing") {
        "temporary_cast_timing"
    } else if map.contains_key("controlled_subtype_death_cast") {
        "controlled_subtype_death_cast"
    } else if map.contains_key("artifact_graveyard_cast_version") {
        "artifact_graveyard_cast_version"
    } else if map.contains_key("one_owned_graveyard_creature_cast") {
        "one_owned_graveyard_creature_cast"
    } else if map.contains_key("loyalty_graveyard_cast") {
        "loyalty_graveyard_cast"
    } else if map.contains_key("library_top_life_play_turn") {
        "library_top_life_play_turn"
    } else {
        "unknown"
    };

    Err(err(format!(
        "unsupported grant_cast_permission instruction shape (`{shape}`): no matching Operation variant"
    )))
}

// ---------------------------------------------------------------------------
// Packet item #11: `win_game`
// ---------------------------------------------------------------------------

/// Fail-closed handler for `win_game`.
pub(super) fn lower_win_game(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 6 {
        return Err(err("win_game requires schema_version >= 6"));
    }
    if !targets.is_empty() {
        return Err(err("win_game does not accept targets"));
    }
    if str_field(map, "op") != Some("win_game") {
        return Err(err("expected op `win_game`"));
    }
    require_allowed_keys(
        map,
        &["op", "player"],
        &[
            "op",
            "player",
            "shared_artifact_name_win_threshold",
            "controlled_basic_land_and_creature_color_coverage_version",
        ],
    )?;
    let player = str_field(map, "player").ok_or_else(|| err("win_game requires string `player`"))?;
    if player != "$controller" {
        return Err(err(format!(
            "win_game currently expects player `$controller` (got `{player}`)"
        )));
    }
    Err(err(
        "unsupported effect instruction opcode `win_game`: Operation::WinGame variant and can't-win guard are not yet defined",
    ))
}

// ---------------------------------------------------------------------------
// Packet item #12: `grant_next_spell_cost_reduction`
// ---------------------------------------------------------------------------

/// Fail-closed handler for `grant_next_spell_cost_reduction`.
pub(super) fn lower_grant_next_spell_cost_reduction(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    _targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 6 {
        return Err(err(
            "grant_next_spell_cost_reduction requires schema_version >= 6",
        ));
    }
    if str_field(map, "op") != Some("grant_next_spell_cost_reduction") {
        return Err(err("expected op `grant_next_spell_cost_reduction`"));
    }
    require_allowed_keys(
        map,
        &["op", "schema_version"],
        &[
            "op",
            "schema_version",
            "amount",
            "spell_query",
            "spell_queries",
            "face_down_only",
            "duration",
            "keyword",
        ],
    )?;
    let _sv = map
        .get("schema_version")
        .and_then(as_u16)
        .ok_or_else(|| err("grant_next_spell_cost_reduction requires integer `schema_version`"))?;
    Err(err(
        "unsupported effect instruction opcode `grant_next_spell_cost_reduction`: requires one-shot delayed CastCostModifier Operation",
    ))
}

// ---------------------------------------------------------------------------
// Packet item #14: `time_travel` (CR 701.55)
// ---------------------------------------------------------------------------

/// Fail-closed handler for `time_travel` (CR 701.55).
pub(super) fn lower_time_travel(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 6 {
        return Err(err("time_travel requires schema_version >= 6"));
    }
    if !targets.is_empty() {
        return Err(err("time_travel does not accept targets"));
    }
    require_exact_keys(map, &["op"])?;
    if str_field(map, "op") != Some("time_travel") {
        return Err(err("expected op `time_travel`"));
    }
    Err(err(
        "unsupported effect instruction opcode `time_travel`: requires Operation::TimeTravel (CR 701.55)",
    ))
}

// ---------------------------------------------------------------------------
// Packet item #18: `grant_cast_cascade`
// ---------------------------------------------------------------------------

/// Fail-closed handler for `grant_cast_cascade`.
pub(super) fn lower_grant_cast_cascade(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 6 {
        return Err(err("grant_cast_cascade requires schema_version >= 6"));
    }
    if !targets.is_empty() {
        return Err(err("grant_cast_cascade does not accept targets"));
    }
    require_exact_keys(map, &["op", "player", "schema_version", "scopes"])?;
    if str_field(map, "op") != Some("grant_cast_cascade") {
        return Err(err("expected op `grant_cast_cascade`"));
    }
    if str_field(map, "player") != Some("$controller") {
        return Err(err(
            "grant_cast_cascade requires `player: \"$controller\"`",
        ));
    }
    if map.get("schema_version").and_then(as_u16) != Some(1) {
        return Err(err("grant_cast_cascade requires `schema_version: 1`"));
    }
    if !map.get("scopes").is_some_and(Value::is_array) {
        return Err(err("grant_cast_cascade `scopes` must be an array"));
    }
    Err(err(
        "unsupported effect instruction opcode `grant_cast_cascade`: requires turn-scoped cast-cascade grant Operation",
    ))
}

// ---------------------------------------------------------------------------
// Packet item #19: `grant_next_spell_payment`
// ---------------------------------------------------------------------------

/// Fail-closed handler for `grant_next_spell_payment`.
pub(super) fn lower_grant_next_spell_payment(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 6 {
        return Err(err(
            "grant_next_spell_payment requires schema_version >= 6",
        ));
    }
    if !targets.is_empty() {
        return Err(err("grant_next_spell_payment does not accept targets"));
    }
    require_exact_keys(map, &["op", "kind", "player", "schema_version"])?;
    if str_field(map, "op") != Some("grant_next_spell_payment") {
        return Err(err("expected op `grant_next_spell_payment`"));
    }
    if str_field(map, "player") != Some("$controller") {
        return Err(err(
            "grant_next_spell_payment requires `player: \"$controller\"`",
        ));
    }
    if map.get("schema_version").and_then(as_u16) != Some(1) {
        return Err(err(
            "grant_next_spell_payment requires `schema_version: 1`",
        ));
    }
    let kind = str_field(map, "kind")
        .ok_or_else(|| err("grant_next_spell_payment requires string `kind`"))?;
    Err(err(format!(
        "unsupported effect instruction opcode `grant_next_spell_payment` (kind=`{kind}`): requires next-spell payment/convoke grant Operation"
    )))
}

// ---------------------------------------------------------------------------
// Focused unit tests (accept + adjacent reject)
// ---------------------------------------------------------------------------

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    use crate::game::lowering::input::{CardProgram, CardRecord};

    fn parse_obj(value: Value) -> Map<String, Value> {
        value.as_object().expect("json object").clone()
    }

    fn make_ability(event: &str, active_zone: &str, coverage: &[&str], capabilities: &[&str]) -> AbilityIR {
        serde_json::from_value(json!({
            "ability_id": "ab1",
            "key": "test:ab1",
            "event": event,
            "active_zone": active_zone,
            "coverage": coverage,
            "capability_dependencies": capabilities,
            "effects": []
        }))
        .expect("minimal AbilityIR")
    }

    fn make_record_and_program() -> (CardRecord, CardProgram) {
        let record: CardRecord = serde_json::from_value(json!({
            "oracle_id": "00000000-0000-0000-0000-000000000000",
            "name": "Synthetic Test Card",
            "faces": []
        }))
        .expect("minimal CardRecord");
        let program: CardProgram = serde_json::from_value(json!({
            "faces": [{
                "face_id": "front",
                "name": "Synthetic Test Card",
                "type_line": "Sorcery"
            }],
            "abilities": []
        }))
        .expect("minimal CardProgram");
        (record, program)
    }

    #[test]
    fn gap_report_covers_all_23_packet_items() {
        assert_eq!(W7_FLOW_SPECIAL_GAP_REPORT.len(), 23);
        let total_dist: u32 = W7_FLOW_SPECIAL_GAP_REPORT.iter().map(|g| g.dist).sum();
        assert_eq!(total_dist, 398);
    }

    #[test]
    fn additional_land_play_accepts_exact_envelope_and_rejects_adjacent() {
        let (record, program) = make_record_and_program();
        let ab = make_ability(
            "resolve",
            "stack",
            &[],
            &["land.play.additional.turn_duration"],
        );
        let mut ctx = LoweringContext::new(&record, &program, 6);
        ctx.current_ability = Some(&ab);
        let mut derivs = Vec::new();

        let ok_map = parse_obj(json!({
            "op": "grant_cast_permission",
            "additional_land_plays": 1,
            "player": "$controller",
            "schema_version": 1
        }));
        assert_eq!(
            lower_grant_cast_permission_extended(&ctx, &ok_map, &[], &mut derivs).unwrap(),
            Operation::AdditionalLandPlay
        );

        // Adjacent reject: wrong additional_land_plays count
        let bad_count = parse_obj(json!({
            "op": "grant_cast_permission",
            "additional_land_plays": 2,
            "player": "$controller",
            "schema_version": 1
        }));
        assert!(lower_grant_cast_permission_extended(&ctx, &bad_count, &[], &mut derivs).is_err());

        // Adjacent reject: graveyard creature cast fails closed
        let chainer = parse_obj(json!({
            "op": "grant_cast_permission",
            "one_owned_graveyard_creature_cast": 1,
            "player": "$controller"
        }));
        let err = lower_grant_cast_permission_extended(&ctx, &chainer, &[], &mut derivs)
            .unwrap_err();
        assert!(err.message.contains("one_owned_graveyard_creature_cast"));
    }

    #[test]
    fn source_frame_accepts_v6_life_gained_and_rejects_v2() {
        let (record, program) = make_record_and_program();
        let ab = make_ability(
            "life.gained",
            "battlefield",
            &["current_ability_fragment_required"],
            &[],
        );

        let mut ctx_v6 = LoweringContext::new(&record, &program, 6);
        ctx_v6.current_ability = Some(&ab);
        assert!(require_admitted_source_frame(&ctx_v6, false, false).is_ok());

        let mut ctx_v2 = LoweringContext::new(&record, &program, 2);
        ctx_v2.current_ability = Some(&ab);
        let err = require_admitted_source_frame(&ctx_v2, false, false).unwrap_err();
        assert!(err.message.contains("schema_version >= 6"));
    }

    #[test]
    fn cast_fact_accepts_kicked_v5_and_rejects_main_phase_cast() {
        let (record, program) = make_record_and_program();
        let ab = make_ability("resolve", "stack", &[], &[]);
        let mut ctx = LoweringContext::new(&record, &program, 6);
        ctx.current_ability = Some(&ab);

        let kicked = parse_obj(json!({
            "op": "apply_if_public_condition",
            "schema_version": 5,
            "player": "$controller",
            "cast_fact": "$context.kicked",
            "condition": {"kind": "kicked_cast", "schema_version": 1}
        }));
        assert!(validate_cast_fact_envelope(&ctx, &kicked).is_ok());

        let main_phase = parse_obj(json!({
            "op": "apply_if_public_condition",
            "schema_version": 1,
            "player": "$controller",
            "cast_fact": "$context.main_phase_cast",
            "condition": {"kind": "cast_during_own_main_phase", "schema_version": 1}
        }));
        let err = validate_cast_fact_envelope(&ctx, &main_phase).unwrap_err();
        assert!(err.message.contains("$context.main_phase_cast"));
    }

    #[test]
    fn fail_closed_handlers_validate_and_report_missing_variants() {
        let (record, program) = make_record_and_program();
        let ab = make_ability("activate", "battlefield", &[], &[]);
        let mut ctx = LoweringContext::new(&record, &program, 6);
        ctx.current_ability = Some(&ab);
        let mut derivs = Vec::new();

        let emblem = parse_obj(json!({
            "op": "create_compiled_emblem",
            "controller": "$controller",
            "emblem": {"name": "Soldier Emblem"}
        }));
        assert!(
            lower_create_compiled_emblem(&ctx, &emblem, &[], &mut derivs)
                .unwrap_err()
                .message
                .contains("Operation::CreateEmblem")
        );

        let sfoa = parse_obj(json!({
            "op": "schedule_fixed_object_action",
            "schema_version": 2,
            "action": "place_counters",
            "amount": 1,
            "counter": "-1/-1",
            "object": "$source.zone_object",
            "source": "$source",
            "timing": "end_of_combat"
        }));
        assert!(
            lower_schedule_fixed_object_action(&ctx, &sfoa, &[], &mut derivs)
                .unwrap_err()
                .message
                .contains("DelayedScheduleTiming")
        );

        let win = parse_obj(json!({"op": "win_game", "player": "$controller"}));
        assert!(
            lower_win_game(&ctx, &win, &[], &mut derivs)
                .unwrap_err()
                .message
                .contains("Operation::WinGame")
        );

        let tt = parse_obj(json!({"op": "time_travel"}));
        assert!(
            lower_time_travel(&ctx, &tt, &[], &mut derivs)
                .unwrap_err()
                .message
                .contains("Operation::TimeTravel")
        );

        let cascade = parse_obj(json!({
            "op": "grant_cast_cascade",
            "player": "$controller",
            "schema_version": 1,
            "scopes": ["creature"]
        }));
        assert!(
            lower_grant_cast_cascade(&ctx, &cascade, &[], &mut derivs)
                .unwrap_err()
                .message
                .contains("grant_cast_cascade")
        );

        let convoke = parse_obj(json!({
            "op": "grant_next_spell_payment",
            "kind": "convoke",
            "player": "$controller",
            "schema_version": 1
        }));
        assert!(
            lower_grant_next_spell_payment(&ctx, &convoke, &[], &mut derivs)
                .unwrap_err()
                .message
                .contains("convoke")
        );

        // Adjacent reject: extra key on time_travel
        let bad_tt = parse_obj(json!({"op": "time_travel", "extra": 1}));
        assert!(
            lower_time_travel(&ctx, &bad_tt, &[], &mut derivs)
                .unwrap_err()
                .message
                .contains("unexpected field")
        );
    }
}
