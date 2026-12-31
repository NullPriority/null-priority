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
//! //   Wave 8M `w8_inst_emblems_choice` / `w8_search_library_ext` hooks:
//! //     `lower_create_compiled_emblem` delegates directly to `w8_inst_emblems_choice::lower_create_compiled_emblem`.
//! //     In `lowering/instructions.rs` (`lower_search` fallback):
//! //       call `super::w7_inst_flow_special::lower_search_library_ext_w8(ctx, map, targets, derivatives)`
//! //     In `lowering/mod.rs` (spell destination admission):
//! //       call `super::w7_inst_flow_special::validate_spell_destination_ext_w8(ctx, active_zone, event, is_spell_form, destination, template_id)`
//! //   Wave 8 `field card must be a string` (`source_attachment` descriptor, 64 commander-legal cards):
//! //     when `map.get("card").is_some_and(Value::is_object)` on `modify_stats_until_end_of_turn` /
//! //     `place_counters` / `regenerate` / `untap` / `grant_declaration_restriction_until_end_of_turn`:
//! //     call `super::w7_inst_flow_special::lower_source_attachment_card_gap_w8(ctx, map, targets, derivatives)`

use serde_json::{Map, Value};

use _np_rules_native::game::artifacts::action_targets::TargetRequirement;
use _np_rules_native::game::artifacts::instruction::{DelayedScheduleTiming, Operation};
use _np_rules_native::game::artifacts::instruction_path::InstructionBranch;
use _np_rules_native::game::artifacts::quantity::{CastOriginFilter, PublicCondition};
use _np_rules_native::game::artifacts::{
    CardType, LibraryCardFilter, LibraryInstruction, LibrarySearchDestination, LibrarySelection,
    TokenDefinition,
};

use super::context::{
    LoweringContext, LoweringResult, as_u16, card_type_from_name, err, exact_u32, is_spell_source,
    mana_color_from_symbol, str_field,
};
use super::input::AbilityIR;
use super::quantities::lower_counter_kind;
use super::w8_search_library_ext::{
    self, SearchDestination, SearchLibraryExtSpec, SearchSelectorSpec, SpellTerminalDestination,
};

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
    "permanent.graveyard",
    "permanent.graveyard.self",
    "permanent.sacrificed",
    "permanent.tap",
    "permanent.turned_face_up",
    "creature.attacks",
    "creature.blocks",
    "creature.becomes_blocked",
    "damage.dealt",
    "damage.dealt.self",
    "damage.received",
    "combat.damage.received",
    "counter.put",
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
        missing_variant: "PublicCondition variants for cast_mana_spent_units (14/14 solo), $context.main_phase_cast (12/12 solo), paid_sacrifice_characteristic_value (8/6 solo), $context.cast_origin (8/1 solo), $context.declared_cast_costs (4/0 solo), $context.paid_alternative_cast (2/0 solo), $context.was_foretold (1/0 solo), $x (1/1 solo), null/other_spell_cast_this_turn (1/1 solo); kicked_cast v10/v11 target_binding (16 cards)",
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
        missing_variant: "Operation variants for temporary_cast_timing (8x), controlled_subtype_death_cast (2x), artifact_graveyard_cast_version (2x), one_owned_graveyard_creature_cast (1x), loyalty_graveyard_cast (2x), library_top_life_play_turn (1x); note Operation::AdditionalLandPlay IS admitted at v6 in effects/admission.rs",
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
        missing_variant: "Operation::WinGame exists in artifacts/instruction.rs:2406 but is rejected in effects/admission/result_operands.rs:813 and unexecuted in effects.rs (missing runtime execution + can't-win guard)",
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

fn require_ability<'a>(ctx: &'a LoweringContext<'_>) -> LoweringResult<&'a AbilityIR> {
    ctx.current_ability
        .ok_or_else(|| err("instruction requires an active ability context"))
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
        if V6_OCCURRENCE_EVENTS.contains(&ab.event.as_str())
            || ab.event.starts_with("saga.chapter.")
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
    if ctx.schema_version >= 6 && ab.event == "card.cycled.self" && ab.active_zone == "hand" {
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
/// Returns `Ok(None)` for the existing admitted kicked-cast envelope
/// (`cast_fact: "$context.kicked"`, `condition.kind: "kicked_cast"`, v4/v5 on v6+)
/// which lowers via `EffectCondition::PaidKicker`, and `Ok(Some(PublicCondition::...))`
/// for the five cast-fact `PublicCondition` variants. Strictly validates and fails
/// closed with exact missing-variant diagnostics for the remaining corpus `cast_fact`
/// shapes (`paid_alternative_cast`, `was_foretold`, `$x`, `other_spell_cast_this_turn`,
/// and `kicked_cast` v10/v11 `target_binding` envelopes).
pub(super) fn validate_cast_fact_envelope(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
) -> LoweringResult<Option<PublicCondition>> {
    let cast_fact = map
        .get("cast_fact")
        .ok_or_else(|| err("validate_cast_fact_envelope requires `cast_fact`"))?;
    let cond_obj = map.get("condition").and_then(Value::as_object);
    let cond_kind = cond_obj.and_then(|c| str_field(c, "kind"));
    let node_sv = map.get("schema_version").and_then(as_u16);

    if let Some(fact_str) = cast_fact.as_str() {
        return match fact_str {
            "$context.kicked" => {
                if cond_kind != Some("kicked_cast") {
                    return Err(err(
                        "cast_fact `$context.kicked` requires `condition.kind: \"kicked_cast\"`",
                    ));
                }
                if matches!(node_sv, Some(10 | 11)) {
                    if !map.get("target_binding").is_some_and(Value::is_object) {
                        return Err(err(
                            "kicked_cast v10/v11 requires object field `target_binding`",
                        ));
                    }
                    return Err(err(
                        "kicked_cast with `target_binding` (EffectCondition::PaidKicker exists) requires cast-time target-schema replacement/conditional group support",
                    ));
                }
                if ctx.schema_version >= 6
                    && matches!(node_sv, Some(4 | 5))
                    && is_spell_source(ctx)
                    && str_field(map, "player") == Some("$controller")
                {
                    return Ok(None);
                }
                Err(err(
                    "kicked_cast `cast_fact` requires schema_version >= 6, node schema_version 4|5, spell source, and player `$controller`",
                ))
            }
            "$context.main_phase_cast" => {
                if cond_kind != Some("cast_during_own_main_phase") {
                    return Err(err(
                        "cast_fact `$context.main_phase_cast` requires `condition.kind: \"cast_during_own_main_phase\"`",
                    ));
                }
                Ok(Some(PublicCondition::CastDuringOwnMainPhase))
            }
            "$context.cast_origin" => {
                let origin = match cond_kind {
                    Some("cast_from_graveyard") => CastOriginFilter::Graveyard,
                    Some("cast_from_exile") => CastOriginFilter::Exile,
                    Some("cast_from_nonhand") => CastOriginFilter::Nonhand,
                    _ => {
                        return Err(err(
                            "cast_fact `$context.cast_origin` requires condition kind `cast_from_graveyard`, `cast_from_exile`, or `cast_from_nonhand`",
                        ));
                    }
                };
                Ok(Some(PublicCondition::CastFromOrigin { origin }))
            }
            "$context.declared_cast_costs" => {
                if cond_kind != Some("declared_cast_cost") {
                    return Err(err(
                        "cast_fact `$context.declared_cast_costs` requires `condition.kind: \"declared_cast_cost\"`",
                    ));
                }
                let cond = cond_obj.expect("cond_kind checked");
                let cost_kind = str_field(cond, "cost_kind")
                    .filter(|s| !s.is_empty())
                    .ok_or_else(|| err("declared_cast_cost requires non-empty string `cost_kind`"))?
                    .to_string();
                let instance_id = match cond.get("instance_id") {
                    None | Some(Value::Null) => None,
                    Some(Value::String(s)) if !s.is_empty() => Some(s.clone()),
                    Some(_) => {
                        return Err(err(
                            "declared_cast_cost `instance_id` must be a non-empty string or null",
                        ));
                    }
                };
                Ok(Some(PublicCondition::DeclaredCastCost {
                    cost_kind,
                    instance_id,
                }))
            }
            "$context.paid_alternative_cast" => {
                if cond_kind != Some("paid_alternative_cast_requirement") {
                    return Err(err(
                        "cast_fact `$context.paid_alternative_cast` requires `condition.kind: \"paid_alternative_cast_requirement\"`",
                    ));
                }
                Err(err(
                    "apply_if_public_condition has unsupported field `cast_fact` (`$context.paid_alternative_cast`): missing PublicCondition::PaidAlternativeCast",
                ))
            }
            "$context.was_foretold" => {
                if cond_kind != Some("foretold_cast") {
                    return Err(err(
                        "cast_fact `$context.was_foretold` requires `condition.kind: \"foretold_cast\"`",
                    ));
                }
                Err(err(
                    "apply_if_public_condition has unsupported field `cast_fact` (`$context.was_foretold`): missing PublicCondition::ForetoldCast",
                ))
            }
            "$x" => {
                if !matches!(
                    cond_kind,
                    Some(
                        "announced_x_additional_tokens"
                            | "announced_x_creature_control_copy"
                            | "announced_x_draw_replacement"
                    )
                ) || map.get("minimum").and_then(as_u16).is_none()
                {
                    return Err(err(
                        "cast_fact `$x` requires an announced_x_* condition and integer `minimum`",
                    ));
                }
                Err(err(
                    "apply_if_public_condition has unsupported field `cast_fact` (`$x`): missing PublicCondition::AnnouncedXAtLeast",
                ))
            }
            _ => Err(err(format!(
                "apply_if_public_condition has unsupported field `cast_fact` (`{fact_str}`): missing PublicCondition variant"
            ))),
        };
    }

    if cast_fact.is_null() {
        if cond_kind == Some("other_spell_cast_this_turn") {
            return Err(err(
                "apply_if_public_condition has unsupported field `cast_fact` (null, `other_spell_cast_this_turn`): TurnMetric::SpellsCast >= 2 is not copy-safe under CR 707.10; requires PublicCondition::OtherSpellCastThisTurn",
            ));
        }
        return Err(err(
            "apply_if_public_condition null `cast_fact` requires `condition.kind: \"other_spell_cast_this_turn\"`",
        ));
    }

    if let Some(obj) = cast_fact.as_object() {
        let kind = str_field(obj, "kind").ok_or_else(|| {
            err("apply_if_public_condition structured `cast_fact` requires string `kind`")
        })?;
        return match kind {
            "cast_mana_spent_units" => {
                require_exact_keys(obj, &["kind", "mana_type", "schema_version"])?;
                if obj.get("schema_version").and_then(as_u16) != Some(1) {
                    return Err(err("cast_mana_spent_units requires `schema_version: 1`"));
                }
                let mana_type_str = str_field(obj, "mana_type")
                    .ok_or_else(|| err("cast_mana_spent_units requires string `mana_type`"))?;
                if cond_kind != Some("mana_spent_at_least") {
                    return Err(err(
                        "cast_mana_spent_units requires `condition.kind: \"mana_spent_at_least\"`",
                    ));
                }
                let mana_type = mana_color_from_symbol(mana_type_str).ok_or_else(|| {
                    err(format!(
                        "cast_mana_spent_units has invalid `mana_type` `{mana_type_str}`"
                    ))
                })?;
                let cond = cond_obj.expect("cond_kind checked");
                if let Some(cond_mana) = str_field(cond, "mana_type") {
                    if mana_color_from_symbol(cond_mana) != Some(mana_type) {
                        return Err(err(
                            "cast_mana_spent_units `mana_type` must match `condition.mana_type`",
                        ));
                    }
                }
                let minimum_val = cond
                    .get("minimum")
                    .ok_or_else(|| err("mana_spent_at_least requires integer `minimum`"))?;
                let minimum = exact_u32(minimum_val, "mana_spent_at_least.minimum")?;
                Ok(Some(PublicCondition::ManaSpentAtLeast {
                    mana_type,
                    minimum,
                }))
            }
            "paid_sacrifice_characteristic_value" => {
                require_exact_keys(obj, &["kind", "condition", "schema_version"])?;
                if !matches!(obj.get("schema_version").and_then(as_u16), Some(1 | 2 | 3)) {
                    return Err(err(
                        "paid_sacrifice_characteristic_value requires `schema_version` 1, 2, or 3",
                    ));
                }
                if !matches!(
                    cond_kind,
                    Some("paid_sacrifice_characteristic" | "paid_sacrifice_suspected")
                ) {
                    return Err(err(
                        "paid_sacrifice_characteristic_value requires condition kind `paid_sacrifice_characteristic` or `paid_sacrifice_suspected`",
                    ));
                }
                let cond = cond_obj.expect("cond_kind checked");
                let suspected = cond_kind == Some("paid_sacrifice_suspected");
                let subject = str_field(cond, "subject")
                    .filter(|s| !s.is_empty())
                    .ok_or_else(|| {
                        err("paid_sacrifice_characteristic_value requires non-empty string `subject`")
                    })?
                    .to_string();
                let r#trait = if suspected {
                    str_field(cond, "trait").unwrap_or("suspected").to_string()
                } else {
                    str_field(cond, "trait")
                        .filter(|s| !s.is_empty())
                        .ok_or_else(|| {
                            err("paid_sacrifice_characteristic requires non-empty string `trait`")
                        })?
                        .to_string()
                };
                Ok(Some(PublicCondition::PaidSacrificeCharacteristic {
                    subject,
                    r#trait,
                    suspected,
                }))
            }
            _ => Err(err(format!(
                "apply_if_public_condition has unsupported structured `cast_fact` kind `{kind}`: missing PublicCondition variant"
            ))),
        };
    }

    Err(err(
        "apply_if_public_condition `cast_fact` must be a known context string, null, or structured object",
    ))
}

// ---------------------------------------------------------------------------
// Packet item #4: `create_compiled_emblem`
// ---------------------------------------------------------------------------

/// Fail-closed handler for `create_compiled_emblem`.
///
/// Delegates to `w8_inst_emblems_choice::lower_create_compiled_emblem` so all
/// three schema-v6 corpus envelopes (`Standard`, `OpponentDrawLoss`,
/// `EachOpponentUpkeepDamage`), controller bindings, target arity, and compiled
/// emblem ability payloads are strictly validated before failing closed on the
/// missing `Operation::CreateEmblem` runtime variant.
///
/// Note: `w8_inst_emblems_choice.rs:153` has a pre-existing latent compile
/// defect (`has_exact_keys` arity/return mismatch) tracked outside this file.
pub(super) fn lower_create_compiled_emblem(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    super::w8_inst_emblems_choice::lower_create_compiled_emblem(ctx, map, targets, derivatives)
}

// ---------------------------------------------------------------------------
// Packet item #5: `schedule_fixed_object_action`
// ---------------------------------------------------------------------------

/// Lower `schedule_fixed_object_action` for closed `end_of_combat` and
/// `next_end_step` `bind_source: true` shapes to
/// `Operation::ScheduleDelayedTrigger`.
///
/// Fails closed on unported `$event.*` / non-source `DelayedObjectBinding`,
/// non-`end_of_combat`/`next_end_step` timings, and unported action payloads.
/// Note: sibling companion `AbilityDefinition` synthesis in
/// `delayed_trigger.rs::collect_from_effect_value` handles both
/// `end_of_combat` and `next_end_step` for `place_counters`, `sacrifice`,
/// and `bounce`.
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

    let schedule_timing = match timing {
        "end_of_combat" => DelayedScheduleTiming::EndOfCombat,
        "next_end_step" => DelayedScheduleTiming::NextEndStep,
        _ => {
            return Err(err(format!(
                "unsupported effect instruction opcode `schedule_fixed_object_action` (action=`{action}`, timing=`{timing}`, object=`{object}`): missing DelayedScheduleTiming variant for `{timing}`"
            )));
        }
    };
    if object.starts_with("$event.") {
        return Err(err(format!(
            "unsupported effect instruction opcode `schedule_fixed_object_action` (action=`{action}`, timing=`{timing}`, object=`{object}`): missing DelayedObjectBinding for `$event.*` reference"
        )));
    }
    let source_ok = map
        .get("source")
        .and_then(Value::as_str)
        .is_none_or(|src| src == "$source");
    if !matches!(object, "$source" | "$source.zone_object") || !source_ok {
        return Err(err(format!(
            "unsupported effect instruction opcode `schedule_fixed_object_action` (action=`{action}`, timing=`{timing}`, object=`{object}`): only `$source` / `$source.zone_object` bindings are supported"
        )));
    }

    match action {
        "place_counters" => {
            let amount = map
                .get("amount")
                .and_then(Value::as_u64)
                .filter(|&n| n >= 1 && u32::try_from(n).is_ok())
                .ok_or_else(|| {
                    err("schedule_fixed_object_action `place_counters` requires positive integer `amount`")
                })?;
            let _ = amount;
            let counter = str_field(map, "counter").ok_or_else(|| {
                err("schedule_fixed_object_action `place_counters` requires string `counter`")
            })?;
            let _ = lower_counter_kind(counter, ctx.schema_version)?;
            let ability_id = schedule_fixed_object_companion_id(ctx)?;
            Ok(Operation::ScheduleDelayedTrigger {
                timing: schedule_timing,
                ability_id,
                bind_source: true,
            })
        }
        "sacrifice" | "bounce" => {
            let ability_id = schedule_fixed_object_companion_id(ctx)?;
            Ok(Operation::ScheduleDelayedTrigger {
                timing: schedule_timing,
                ability_id,
                bind_source: true,
            })
        }
        _ => Err(err(format!(
            "unsupported effect instruction opcode `schedule_fixed_object_action` (action=`{action}`, timing=`{timing}`, object=`{object}`): missing fixed-object action payload for `{action}`"
        ))),
    }
}

fn schedule_fixed_object_companion_id(ctx: &LoweringContext<'_>) -> LoweringResult<String> {
    let ability = ctx
        .current_ability
        .ok_or_else(|| err("schedule_fixed_object_action requires an active ability context"))?;
    let base = if ability.key.trim().is_empty() {
        ability.ability_id.trim()
    } else {
        ability.key.trim()
    };
    if base.is_empty() {
        return Err(err(
            "schedule_fixed_object_action requires a non-empty ability id",
        ));
    }
    let idx = ctx.current_instruction_index.unwrap_or(0);
    let mut id = format!("{base}:delayed:{idx}");
    if let Some(mode) = ctx.current_mode {
        id.push_str(&format!(":m{mode}"));
    }
    let depth = usize::from(ctx.instruction_child_depth).min(ctx.instruction_children.len());
    for child in ctx.instruction_children[..depth].iter().flatten() {
        let tag = match child.branch {
            InstructionBranch::Sequence => "s".to_string(),
            InstructionBranch::Optional => "o".to_string(),
            InstructionBranch::Then => "t".to_string(),
            InstructionBranch::Else => "e".to_string(),
            InstructionBranch::OptionBranch { index } => format!("b{index}"),
        };
        id.push_str(&format!(":{tag}{}", child.slot));
    }
    Ok(id)
}

// ---------------------------------------------------------------------------
// Packet item #8: `grant_cast_permission` (extended dispatcher)
// ---------------------------------------------------------------------------

/// Extended `grant_cast_permission` handler.
///
/// Lowers the existing closed shape (`additional_land_plays == 1`) directly to
/// `Operation::AdditionalLandPlay` (admitted at schema v6 in
/// `effects/admission.rs` and executed in `effects.rs`). Allows any admitted
/// resolving source frame (stack spell, v6 battlefield occurrence, or v6
/// battlefield activation) and sibling-targeted abilities since
/// `Operation::AdditionalLandPlay` itself binds no target slot.
/// All other corpus shapes fail closed with exact missing-variant diagnostics.
pub(super) fn lower_grant_cast_permission_extended(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    _targets: &[TargetRequirement],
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
        if require_admitted_source_frame(ctx, true, true).is_err()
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
    let player =
        str_field(map, "player").ok_or_else(|| err("win_game requires string `player`"))?;
    if player != "$controller" {
        return Err(err(format!(
            "win_game currently expects player `$controller` (got `{player}`)"
        )));
    }
    Err(err(
        "unsupported effect instruction opcode `win_game`: Operation::WinGame exists in artifacts/instruction.rs:2406 but is rejected in effects/admission/result_operands.rs:813 and has no execution arm in effects.rs",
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
        return Err(err("grant_cast_cascade requires `player: \"$controller\"`"));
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
        return Err(err("grant_next_spell_payment requires schema_version >= 6"));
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
        return Err(err("grant_next_spell_payment requires `schema_version: 1`"));
    }
    let kind = str_field(map, "kind")
        .ok_or_else(|| err("grant_next_spell_payment requires string `kind`"))?;
    Err(err(format!(
        "unsupported effect instruction opcode `grant_next_spell_payment` (kind=`{kind}`): requires next-spell payment/convoke grant Operation"
    )))
}

// ---------------------------------------------------------------------------
// Wave 8M: `w8_search_library_ext` integration (library search + spell dest)
// ---------------------------------------------------------------------------

fn map_card_types(names: &[String], label: &str) -> LoweringResult<Vec<CardType>> {
    let mut out = Vec::with_capacity(names.len());
    for name in names {
        let card_type = card_type_from_name(name)
            .ok_or_else(|| err(format!("{label} contains unknown card type `{name}`")))?;
        out.push(card_type);
    }
    Ok(out)
}

/// Schema-v6-gated lowering entrypoint backed by `w8_search_library_ext::parse_search_library_ext`.
///
/// Strictly lossless `Ok(...)` lowering using existing `artifacts/` variants:
/// - `TargetedSiblingLandSearch` with `destination == Battlefield` maps to
///   `Operation::Library { instruction: LibraryInstruction::Selection { selection: LibrarySelection::SearchLibrary { filter, max_count, destination, reveal: false } } }`.
///   `effects/admission.rs` admits `LibrarySelection::SearchLibrary` at `schema_version >= 6`
///   even when sibling effects declare targets, and CR 701.19b permits failing to find on
///   stated-quality hidden-library searches.
///
/// All other `SearchLibraryExtSpec` shapes (and `TargetedSiblingLandSearch` targeting `Hand`
/// without an explicit reveal policy or `Exile` which lacks a `LibrarySearchDestination` variant)
/// fail closed with exact missing-variant diagnostics.
#[allow(dead_code)]
pub(super) fn lower_search_library_ext_w8(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    _targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 6 {
        return Err(err("search_library_ext requires schema_version >= 6"));
    }
    let spec = w8_search_library_ext::parse_search_library_ext(u32::from(ctx.schema_version), map)?;
    match spec {
        SearchLibraryExtSpec::TargetedSiblingLandSearch(s) => {
            if s.count.maximum == 0 {
                return Err(err(
                    "targeted-sibling land search requires count.maximum >= 1 for LibrarySelection::SearchLibrary",
                ));
            }
            let destination = match (s.destination, s.enters_tapped_override) {
                (SearchDestination::Battlefield, true) => {
                    LibrarySearchDestination::BattlefieldTapped
                }
                (SearchDestination::Battlefield, false) => LibrarySearchDestination::Battlefield,
                (SearchDestination::Hand, _) => {
                    return Err(err(
                        "targeted-sibling land search to `hand` lacks an explicit `reveal` flag (CR 701.19b); failing closed",
                    ));
                }
                (SearchDestination::Exile, _) => {
                    return Err(err(
                        "targeted-sibling land search to `exile` has no matching LibrarySearchDestination variant",
                    ));
                }
            };
            let filter = match s.selector {
                SearchSelectorSpec::SupertypesAndTypes(sel) => LibraryCardFilter {
                    supertypes_all: sel.supertypes,
                    types_all: map_card_types(&sel.types, "search.selector.types")?,
                    ..LibraryCardFilter::default()
                },
                SearchSelectorSpec::SubtypesAnyAndTypes(sel) => LibraryCardFilter {
                    subtypes_any: sel.subtypes_any,
                    types_all: map_card_types(&sel.types, "search.selector.types")?,
                    ..LibraryCardFilter::default()
                },
                other => {
                    return Err(err(format!(
                        "targeted-sibling land search selector {other:?} is not admitted on LibraryCardFilter"
                    )));
                }
            };
            Ok(Operation::Library {
                instruction: LibraryInstruction::Selection {
                    selection: LibrarySelection::SearchLibrary {
                        filter,
                        max_count: s.count.maximum,
                        destination,
                        reveal: false,
                    },
                },
            })
        }
        SearchLibraryExtSpec::PartnerWithEntrySearch(_) => Err(err(
            "partner-with library search (`searching_player: \"$target.0\"`, `selector.names`) requires target-player library-only named search (Operation::SearchNamedLibraryOrGraveyard searches controller library+graveyard)",
        )),
        SearchLibraryExtSpec::TargetedLibraryExile(_) => Err(err(
            "targeted library exile (`library_player: \"$target.0\"`, `destination: \"exile\"`) lacks a matching LibrarySearchDestination/Operation variant",
        )),
        SearchLibraryExtSpec::TargetNameMultizoneExile(_) => Err(err(
            "target-name multizone exile (`name_target: \"$target.0\"`) lacks a matching multizone named-exile Operation variant",
        )),
        SearchLibraryExtSpec::PublicSearchOpponentSplit(_) => Err(err(
            "public library search with opponent split (`public_search_chooser: \"$target.0\"`) lacks a matching Operation variant",
        )),
        SearchLibraryExtSpec::TargetCreatureNameSearch(_) => Err(err(
            "target-creature-name library search (`name_target: \"$target.0\"`) lacks a matching Operation variant",
        )),
        SearchLibraryExtSpec::TargetPlayerBasicLandSearch(_) => Err(err(
            "target-player basic land search (`searching_player: \"$target.0\"`) requires a player-targeted library search variant (LibraryInstruction::SearchTargetControllerBasic binds a permanent's TargetController)",
        )),
        SearchLibraryExtSpec::TargetPairPrivateLibrarySearch(_) => Err(err(
            "paired-player private library search (`targeted_players: \"$targets\"`) lacks a matching Operation variant",
        )),
        SearchLibraryExtSpec::AllPlayerBasicLandSearch(_) => Err(err(
            "all-player basic land search (`all_player_basic_land_search`) lacks a matching Operation variant",
        )),
    }
}

/// Schema-v6-gated validator for terminal spell destinations backed by
/// `w8_search_library_ext::parse_spell_destination`.
///
/// Remains fail-closed because `Operation::MoveSourceToOwnerZone` currently
/// executes via `bindings::live_battlefield_source` (skipping resolving stack
/// spells) and `state::objects::LibraryPosition` has no `Shuffle` variant.
#[allow(dead_code)]
pub(super) fn validate_spell_destination_ext_w8(
    ctx: &LoweringContext<'_>,
    active_zone: &str,
    event: &str,
    is_spell_form: bool,
    destination: &str,
    template_id: &str,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 6 {
        return Err(err("spell_destination_ext requires schema_version >= 6"));
    }
    let spec = w8_search_library_ext::parse_spell_destination(
        u32::from(ctx.schema_version),
        active_zone,
        event,
        is_spell_form,
        destination,
        template_id,
    )?;
    match spec.destination {
        SpellTerminalDestination::Exile => Err(err(
            "spell terminal self-exile requires stack-source support on Operation::MoveSourceToOwnerZone (effects/move_library.rs currently requires live_battlefield_source)",
        )),
        SpellTerminalDestination::LibraryShuffle => Err(err(
            "spell terminal self-shuffle requires stack-source MoveSourceToOwnerZone and LibraryPosition::Shuffle",
        )),
        SpellTerminalDestination::LibraryBottom => Err(err(
            "spell terminal self-bottom requires stack-source support on Operation::MoveSourceToOwnerZone (effects/move_library.rs currently requires live_battlefield_source)",
        )),
    }
}

// ---------------------------------------------------------------------------
// Wave 8: `card: { kind: "source_attachment", ... }` descriptor (64 cards)
// ---------------------------------------------------------------------------

/// Closed Wave 8 descriptor for Aura/Equipment instructions whose `card` field
/// is a structured `source_attachment` object rather than a string target ref
/// (e.g. Adventuring Gear, Keldon Mantle, Shape of the Wiitigo, Freed from the
/// Real, Ring of Valkas, Ring of Xathrid, Vivien's Talent, Nettling Curse).
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub(super) enum AttachmentRelation {
    EnchantedObject,
    EquippedObject,
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub(super) enum AttachmentRequiredCardType {
    Creature,
    Permanent,
    Planeswalker,
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub(super) struct SourceAttachmentRef {
    pub relation: AttachmentRelation,
    pub required_card_type: AttachmentRequiredCardType,
    pub required_color: Option<u8>,
    pub schema_version: u16,
}

fn parse_mana_color_byte(raw: &str) -> Option<u8> {
    match raw {
        "W" => Some(b'W'),
        "U" => Some(b'U'),
        "B" => Some(b'B'),
        "R" => Some(b'R'),
        "G" => Some(b'G'),
        _ => None,
    }
}

/// Strictly validates a `{ "kind": "source_attachment", ... }` descriptor
/// matching the Wave 8 corpus envelope (`schema_version` 1, 2, or 3).
pub(super) fn parse_source_attachment_ref(val: &Value) -> LoweringResult<SourceAttachmentRef> {
    let map = val
        .as_object()
        .ok_or_else(|| err("source_attachment `card` must be an object"))?;
    if str_field(map, "kind") != Some("source_attachment") {
        return Err(err(
            "structured `card` descriptor requires `kind: \"source_attachment\"`",
        ));
    }
    let sv = map
        .get("schema_version")
        .and_then(as_u16)
        .ok_or_else(|| err("source_attachment requires integer `schema_version`"))?;
    match sv {
        1 | 2 => {
            require_exact_keys(
                map,
                &["kind", "relation", "required_card_type", "schema_version"],
            )?;
        }
        3 => {
            require_exact_keys(
                map,
                &[
                    "kind",
                    "relation",
                    "required_card_type",
                    "required_color",
                    "schema_version",
                ],
            )?;
        }
        other => {
            return Err(err(format!(
                "source_attachment has unsupported `schema_version` {other} (expected 1, 2, or 3)"
            )));
        }
    }

    let relation = match str_field(map, "relation") {
        Some("enchanted_object") => AttachmentRelation::EnchantedObject,
        Some("equipped_object") => AttachmentRelation::EquippedObject,
        Some(other) => {
            return Err(err(format!(
                "source_attachment has unsupported `relation` `{other}`"
            )));
        }
        None => {
            return Err(err("source_attachment requires string `relation`"));
        }
    };

    let required_card_type = match str_field(map, "required_card_type") {
        Some("creature") => AttachmentRequiredCardType::Creature,
        Some("permanent") => AttachmentRequiredCardType::Permanent,
        Some("planeswalker") => AttachmentRequiredCardType::Planeswalker,
        Some(other) => {
            return Err(err(format!(
                "source_attachment has unsupported `required_card_type` `{other}`"
            )));
        }
        None => {
            return Err(err(
                "source_attachment requires string `required_card_type`",
            ));
        }
    };

    let required_color = if sv == 3 {
        let color_str = str_field(map, "required_color")
            .ok_or_else(|| err("source_attachment v3 requires string `required_color`"))?;
        let byte = parse_mana_color_byte(color_str).ok_or_else(|| {
            err(format!(
                "source_attachment has invalid `required_color` `{color_str}`"
            ))
        })?;
        Some(byte)
    } else {
        None
    };

    Ok(SourceAttachmentRef {
        relation,
        required_card_type,
        required_color,
        schema_version: sv,
    })
}

/// Fail-closed Wave 8 handler for instructions whose `card` field is a
/// validated `source_attachment` object (64 commander-legal cards).
///
/// `artifacts/instruction.rs` currently encodes `ModifyTarget`, `AddCounters`,
/// `Regenerate`, `UntapTarget`, and `GrantDeclarationRestriction` strictly
/// with an announced `target: u8` slot and has no `SourceAttachment` target
/// reference variant (nor attached-object operation variants). Rather than
/// silently dropping the attachment filter or forging a target slot, this
/// validates the descriptor and returns the exact missing-variant diagnostic.
pub(super) fn lower_source_attachment_card_gap_w8(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 6 {
        return Err(err(
            "source_attachment `card` instruction requires schema_version >= 6",
        ));
    }
    if !targets.is_empty() {
        return Err(err(
            "source_attachment `card` instruction cannot bind additional announced targets",
        ));
    }
    let op = str_field(map, "op").ok_or_else(|| err("instruction requires string `op`"))?;
    let card = map
        .get("card")
        .ok_or_else(|| err("source_attachment handler requires field `card`"))?;
    let attachment = parse_source_attachment_ref(card)?;

    let missing_variant = match op {
        "modify_stats_until_end_of_turn" => {
            "Operation::ModifyAttached (e.g. Adventuring Gear, Keldon Mantle)"
        }
        "place_counters" => {
            "Operation::AddCountersToAttached (e.g. Shape of the Wiitigo, Ring of Valkas, Vivien's Talent)"
        }
        "regenerate" => "Operation::RegenerateAttached (e.g. Keldon Mantle, Ring of Xathrid)",
        "untap" => "Operation::UntapAttached (e.g. Freed from the Real, Silken Strength, Sting)",
        "grant_declaration_restriction_until_end_of_turn" => {
            "Operation::GrantAttachedDeclarationRestriction (e.g. Nettling Curse)"
        }
        other => {
            return Err(err(format!(
                "source_attachment `card` is not supported on opcode `{other}`"
            )));
        }
    };

    Err(err(format!(
        "opcode `{op}` with `card.kind = source_attachment` (relation={:?}, required_card_type={:?}, required_color={:?}, sv={}) requires new {missing_variant} variant in `artifacts/instruction.rs`",
        attachment.relation,
        attachment.required_card_type,
        attachment.required_color,
        attachment.schema_version,
    )))
}

// ---------------------------------------------------------------------------
// Focused unit tests (accept + adjacent reject)
// ---------------------------------------------------------------------------

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    use crate::lowering::input::{CardProgram, CardRecord};

    fn parse_obj(value: Value) -> Map<String, Value> {
        value.as_object().expect("json object").clone()
    }

    fn make_ability(
        event: &str,
        active_zone: &str,
        coverage: &[&str],
        capabilities: &[&str],
    ) -> AbilityIR {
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

        // Enter the Unknown shape: sibling target present, Operation::AdditionalLandPlay binds none
        assert_eq!(
            lower_grant_cast_permission_extended(
                &ctx,
                &ok_map,
                &[TargetRequirement::OpponentPlayer],
                &mut derivs,
            )
            .unwrap(),
            Operation::AdditionalLandPlay
        );

        // Sword of Forge and Frontier shape: v6 battlefield damage.dealt trigger
        let dmg_ab = make_ability(
            "damage.dealt",
            "battlefield",
            &["current_ability_fragment_required"],
            &["land.play.additional.turn_duration"],
        );
        let mut dmg_ctx = LoweringContext::new(&record, &program, 6);
        dmg_ctx.current_ability = Some(&dmg_ab);
        assert_eq!(
            lower_grant_cast_permission_extended(&dmg_ctx, &ok_map, &[], &mut derivs).unwrap(),
            Operation::AdditionalLandPlay
        );

        // Hearthhull, the Worldseed shape: v6 battlefield activate
        let act_ab = make_ability(
            "activate",
            "battlefield",
            &[],
            &["land.play.additional.turn_duration"],
        );
        let mut act_ctx = LoweringContext::new(&record, &program, 6);
        act_ctx.current_ability = Some(&act_ab);
        assert_eq!(
            lower_grant_cast_permission_extended(&act_ctx, &ok_map, &[], &mut derivs).unwrap(),
            Operation::AdditionalLandPlay
        );

        // Adjacent reject: wrong additional_land_plays count (including Summer Bloom == 3)
        let bad_count = parse_obj(json!({
            "op": "grant_cast_permission",
            "additional_land_plays": 2,
            "player": "$controller",
            "schema_version": 1
        }));
        assert!(lower_grant_cast_permission_extended(&ctx, &bad_count, &[], &mut derivs).is_err());

        let summer_bloom = parse_obj(json!({
            "op": "grant_cast_permission",
            "additional_land_plays": 3,
            "player": "$controller",
            "schema_version": 1
        }));
        assert!(
            lower_grant_cast_permission_extended(&ctx, &summer_bloom, &[], &mut derivs).is_err()
        );

        // Adjacent reject: missing land.play.additional.turn_duration capability
        let no_cap_ab = make_ability("resolve", "stack", &[], &[]);
        let mut no_cap_ctx = LoweringContext::new(&record, &program, 6);
        no_cap_ctx.current_ability = Some(&no_cap_ab);
        assert!(
            lower_grant_cast_permission_extended(&no_cap_ctx, &ok_map, &[], &mut derivs).is_err()
        );

        // Adjacent reject: graveyard creature cast fails closed
        let chainer = parse_obj(json!({
            "op": "grant_cast_permission",
            "one_owned_graveyard_creature_cast": 1,
            "player": "$controller"
        }));
        let err =
            lower_grant_cast_permission_extended(&ctx, &chainer, &[], &mut derivs).unwrap_err();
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

        // Widened v6 battlefield occurrence events and card.cycled.self in hand
        for (event, zone, cov) in [
            (
                "permanent.graveyard",
                "battlefield",
                &["current_ability_fragment_required"][..],
            ),
            (
                "permanent.sacrificed",
                "battlefield",
                &["current_ability_fragment_required"][..],
            ),
            (
                "permanent.tap",
                "battlefield",
                &["current_ability_fragment_required"][..],
            ),
            (
                "damage.received",
                "battlefield",
                &["current_ability_fragment_required"][..],
            ),
            (
                "combat.damage.received",
                "battlefield",
                &["current_ability_fragment_required"][..],
            ),
            (
                "creature.becomes_blocked",
                "battlefield",
                &["current_ability_fragment_required"][..],
            ),
            (
                "counter.put",
                "battlefield",
                &["current_ability_fragment_required"][..],
            ),
            ("card.cycled.self", "hand", &[][..]),
        ] {
            let ev_ab = make_ability(event, zone, cov, &[]);
            let mut ev_v6 = LoweringContext::new(&record, &program, 6);
            ev_v6.current_ability = Some(&ev_ab);
            assert!(
                require_admitted_source_frame(&ev_v6, false, false).is_ok(),
                "expected v6 source frame ok for ({event}, {zone})"
            );
            let mut ev_v5 = LoweringContext::new(&record, &program, 5);
            ev_v5.current_ability = Some(&ev_ab);
            assert!(
                require_admitted_source_frame(&ev_v5, false, false).is_err(),
                "expected v5 source frame reject for ({event}, {zone})"
            );
        }

        // Adjacent reject: card.cycled.self outside hand
        let bad_cycle = make_ability("card.cycled.self", "battlefield", &[], &[]);
        let mut bad_cycle_ctx = LoweringContext::new(&record, &program, 6);
        bad_cycle_ctx.current_ability = Some(&bad_cycle);
        assert!(require_admitted_source_frame(&bad_cycle_ctx, false, false).is_err());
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
        assert_eq!(validate_cast_fact_envelope(&ctx, &kicked).unwrap(), None);

        let main_phase = parse_obj(json!({
            "op": "apply_if_public_condition",
            "schema_version": 27,
            "player": "$controller",
            "cast_fact": "$context.main_phase_cast",
            "condition": {"kind": "cast_during_own_main_phase", "schema_version": 1}
        }));
        assert_eq!(
            validate_cast_fact_envelope(&ctx, &main_phase).unwrap(),
            Some(PublicCondition::CastDuringOwnMainPhase)
        );

        // Tear Asunder (kicked_cast v11 with target_binding)
        let tear_asunder = parse_obj(json!({
            "op": "apply_if_public_condition",
            "schema_version": 11,
            "player": "$controller",
            "cast_fact": "$context.kicked",
            "condition": {"kind": "kicked_cast", "schema_version": 1},
            "target_binding": {"schema_version": 1, "kicked": {}, "normal": {}}
        }));
        assert!(
            validate_cast_fact_envelope(&ctx, &tear_asunder)
                .unwrap_err()
                .message
                .contains("target_binding")
        );

        // Increasing Devotion (cast_origin / cast_from_graveyard v23)
        let inc_devotion = parse_obj(json!({
            "op": "apply_if_public_condition",
            "schema_version": 23,
            "player": "$controller",
            "cast_fact": "$context.cast_origin",
            "condition": {"kind": "cast_from_graveyard", "schema_version": 1}
        }));
        assert_eq!(
            validate_cast_fact_envelope(&ctx, &inc_devotion).unwrap(),
            Some(PublicCondition::CastFromOrigin {
                origin: CastOriginFilter::Graveyard,
            })
        );

        // Unnerving Assault (cast_mana_spent_units v6)
        let mana_spent = parse_obj(json!({
            "op": "apply_if_public_condition",
            "schema_version": 6,
            "player": "$controller",
            "cast_fact": {"kind": "cast_mana_spent_units", "mana_type": "U", "schema_version": 1},
            "condition": {"kind": "mana_spent_at_least", "mana_type": "U", "minimum": 1, "schema_version": 1}
        }));
        assert_eq!(
            validate_cast_fact_envelope(&ctx, &mana_spent).unwrap(),
            Some(PublicCondition::ManaSpentAtLeast {
                mana_type: _np_rules_native::game::artifacts::ManaColor::Blue,
                minimum: 1,
            })
        );

        // Ebon Praetor (paid_sacrifice_characteristic_value v14)
        let paid_sac = parse_obj(json!({
            "op": "apply_if_public_condition",
            "schema_version": 14,
            "player": "$controller",
            "cast_fact": {
                "kind": "paid_sacrifice_characteristic_value",
                "schema_version": 2,
                "condition": {"kind": "paid_sacrifice_characteristic", "schema_version": 1, "subject": "creature", "trait": "thrull"}
            },
            "condition": {"kind": "paid_sacrifice_characteristic", "schema_version": 1, "subject": "creature", "trait": "thrull"}
        }));
        assert_eq!(
            validate_cast_fact_envelope(&ctx, &paid_sac).unwrap(),
            Some(PublicCondition::PaidSacrificeCharacteristic {
                subject: "creature".to_string(),
                r#trait: "thrull".to_string(),
                suspected: false,
            })
        );

        // Stonesplitter Bolt (declared_cast_costs v12)
        let declared = parse_obj(json!({
            "op": "apply_if_public_condition",
            "schema_version": 12,
            "player": "$controller",
            "cast_fact": "$context.declared_cast_costs",
            "condition": {"kind": "declared_cast_cost", "cost_kind": "bargain", "instance_id": "front:bargain:1", "schema_version": 1}
        }));
        assert_eq!(
            validate_cast_fact_envelope(&ctx, &declared).unwrap(),
            Some(PublicCondition::DeclaredCastCost {
                cost_kind: "bargain".to_string(),
                instance_id: Some("front:bargain:1".to_string()),
            })
        );

        // Slick Sequence (null cast_fact / other_spell_cast_this_turn v22)
        let slick = parse_obj(json!({
            "op": "apply_if_public_condition",
            "schema_version": 22,
            "player": "$controller",
            "cast_fact": null,
            "condition": {"kind": "other_spell_cast_this_turn", "schema_version": 1}
        }));
        assert!(
            validate_cast_fact_envelope(&ctx, &slick)
                .unwrap_err()
                .message
                .contains("OtherSpellCastThisTurn")
        );

        // Adjacent reject: malformed cast_mana_spent_units extra key
        let bad_mana = parse_obj(json!({
            "op": "apply_if_public_condition",
            "schema_version": 6,
            "player": "$controller",
            "cast_fact": {"kind": "cast_mana_spent_units", "mana_type": "U", "schema_version": 1, "extra": true},
            "condition": {"kind": "mana_spent_at_least", "mana_type": "U", "minimum": 1, "schema_version": 1}
        }));
        assert!(
            validate_cast_fact_envelope(&ctx, &bad_mana)
                .unwrap_err()
                .message
                .contains("unexpected field")
        );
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
            "emblem": {
                "schema_version": 1,
                "oracle_id": "05e6b243-48a6-4a42-bc5f-413441de9c33",
                "abilities": [{
                    "capabilities": ["combat.block.flying", "object.emblem.compiled_abilities"],
                    "event": "characteristics.evaluate",
                    "kind": "static",
                    "semantic_key": "05e6b243:static:granted:1",
                    "text": "Creatures you control get +2/+2 and have flying."
                }]
            }
        }));
        assert!(matches!(
            lower_create_compiled_emblem(&ctx, &emblem, &[], &mut derivs),
            Ok(Operation::CreateEmblem(_))
        ));

        // Adjacent reject: malformed emblem payload fails strict w8_inst_emblems_choice validator
        let bad_emblem = parse_obj(json!({
            "op": "create_compiled_emblem",
            "controller": "$controller",
            "emblem": {"name": "Soldier Emblem"}
        }));
        assert!(lower_create_compiled_emblem(&ctx, &bad_emblem, &[], &mut derivs).is_err());

        // Adjacent reject: opponent draw-loss variant requires a target requirement
        let mut opp_emblem = emblem.clone();
        opp_emblem.insert("controller".into(), json!("$target.0"));
        opp_emblem.insert("opponent_draw_loss_emblem_version".into(), json!(1));
        assert!(
            lower_create_compiled_emblem(&ctx, &opp_emblem, &[], &mut derivs)
                .unwrap_err()
                .message
                .contains("target requirement")
        );

        // Adjacent reject: pre-v6 emblem rejected
        let mut ctx_v5 = LoweringContext::new(&record, &program, 5);
        ctx_v5.current_ability = Some(&ab);
        assert!(
            lower_create_compiled_emblem(&ctx_v5, &emblem, &[], &mut derivs)
                .unwrap_err()
                .message
                .contains("schema_version >= 6")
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
        assert_eq!(
            lower_schedule_fixed_object_action(&ctx, &sfoa, &[], &mut derivs).unwrap(),
            Operation::ScheduleDelayedTrigger {
                timing: DelayedScheduleTiming::EndOfCombat,
                ability_id: "test:ab1:delayed:0".to_string(),
                bind_source: true,
            }
        );

        let sfoa_event = parse_obj(json!({
            "op": "schedule_fixed_object_action",
            "schema_version": 2,
            "action": "place_counters",
            "amount": 1,
            "counter": "-1/-1",
            "object": "$event.damaged_permanent",
            "source": "$source",
            "timing": "end_of_combat"
        }));
        assert!(
            lower_schedule_fixed_object_action(&ctx, &sfoa_event, &[], &mut derivs)
                .unwrap_err()
                .message
                .contains("DelayedObjectBinding")
        );

        let sfoa_timing = parse_obj(json!({
            "op": "schedule_fixed_object_action",
            "schema_version": 2,
            "action": "place_counters",
            "amount": 1,
            "counter": "-1/-1",
            "object": "$source.zone_object",
            "source": "$source",
            "timing": "end_of_turn"
        }));
        assert!(
            lower_schedule_fixed_object_action(&ctx, &sfoa_timing, &[], &mut derivs)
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

    #[test]
    fn wave8_source_attachment_validates_all_shapes_and_rejects_malformed() {
        let (record, program) = make_record_and_program();
        let ab = make_ability("activate", "battlefield", &[], &[]);
        let mut ctx = LoweringContext::new(&record, &program, 6);
        ctx.current_ability = Some(&ab);
        let mut derivs = Vec::new();

        // Adventuring Gear (equipped_object, permanent, sv=2)
        let adventuring_gear = parse_obj(json!({
            "op": "modify_stats_until_end_of_turn",
            "power": 2,
            "toughness": 2,
            "card": {
                "kind": "source_attachment",
                "relation": "equipped_object",
                "required_card_type": "permanent",
                "schema_version": 2
            }
        }));
        let err_ag = lower_source_attachment_card_gap_w8(&ctx, &adventuring_gear, &[], &mut derivs)
            .unwrap_err()
            .message;
        assert!(err_ag.contains("Operation::ModifyAttached"));

        // Keldon Mantle (enchanted_object, creature, sv=1, regenerate)
        let keldon_regen = parse_obj(json!({
            "op": "regenerate",
            "card": {
                "kind": "source_attachment",
                "relation": "enchanted_object",
                "required_card_type": "creature",
                "schema_version": 1
            }
        }));
        let err_km = lower_source_attachment_card_gap_w8(&ctx, &keldon_regen, &[], &mut derivs)
            .unwrap_err()
            .message;
        assert!(err_km.contains("Operation::RegenerateAttached"));

        // Ring of Valkas (equipped_object, creature, required_color: "R", sv=3)
        let ring = parse_obj(json!({
            "op": "place_counters",
            "amount": 1,
            "counter": "+1/+1",
            "source": "$source",
            "card": {
                "kind": "source_attachment",
                "relation": "equipped_object",
                "required_card_type": "creature",
                "required_color": "R",
                "schema_version": 3
            }
        }));
        let err_rv = lower_source_attachment_card_gap_w8(&ctx, &ring, &[], &mut derivs)
            .unwrap_err()
            .message;
        assert!(err_rv.contains("Operation::AddCountersToAttached"));
        assert!(err_rv.contains("Some(82)"));

        // Vivien's Talent (planeswalker)
        let vivien = json!({
            "kind": "source_attachment",
            "relation": "enchanted_object",
            "required_card_type": "planeswalker",
            "schema_version": 1
        });
        assert_eq!(
            parse_source_attachment_ref(&vivien)
                .unwrap()
                .required_card_type,
            AttachmentRequiredCardType::Planeswalker
        );

        // Adjacent rejects: v3 missing required_color, v1 extra key, bad relation, bad card type, v5 ctx
        assert!(
            parse_source_attachment_ref(&json!({
                "kind": "source_attachment",
                "relation": "equipped_object",
                "required_card_type": "creature",
                "schema_version": 3
            }))
            .is_err()
        );
        assert!(
            parse_source_attachment_ref(&json!({
                "kind": "source_attachment",
                "relation": "enchanted_object",
                "required_card_type": "creature",
                "schema_version": 1,
                "extra": true
            }))
            .is_err()
        );
        assert!(
            parse_source_attachment_ref(&json!({
                "kind": "source_attachment",
                "relation": "fortified_object",
                "required_card_type": "land",
                "schema_version": 1
            }))
            .is_err()
        );

        let mut ctx_v5 = LoweringContext::new(&record, &program, 5);
        ctx_v5.current_ability = Some(&ab);
        assert!(
            lower_source_attachment_card_gap_w8(&ctx_v5, &keldon_regen, &[], &mut derivs).is_err()
        );
    }

    #[test]
    fn wave8m_search_library_ext_and_spell_destination() {
        let (record, program) = make_record_and_program();
        let ab = make_ability("resolve", "stack", &[], &[]);
        let mut ctx = LoweringContext::new(&record, &program, 6);
        ctx.current_ability = Some(&ab);
        let mut derivs = Vec::new();

        // Strictly lossless: untargeted sibling land search (subtypes_any + battlefield tapped)
        let forest_tapped = parse_obj(json!({
            "op": "search",
            "zone": "library",
            "shuffle_after": true,
            "destination": "battlefield",
            "enters_tapped_override": true,
            "count": {"minimum": 1, "maximum": 1},
            "selector": {"subtypes_any": ["forest"], "types": ["land"]}
        }));
        assert_eq!(
            lower_search_library_ext_w8(&ctx, &forest_tapped, &[], &mut derivs).unwrap(),
            Operation::Library {
                instruction: LibraryInstruction::Selection {
                    selection: LibrarySelection::SearchLibrary {
                        filter: LibraryCardFilter {
                            subtypes_any: vec!["forest".to_string()],
                            types_all: vec![CardType::Land],
                            ..LibraryCardFilter::default()
                        },
                        max_count: 1,
                        destination: LibrarySearchDestination::BattlefieldTapped,
                        reveal: false,
                    },
                },
            }
        );

        // Strictly lossless: untargeted sibling land search (supertypes + battlefield untapped)
        let basic_untapped = parse_obj(json!({
            "op": "search",
            "zone": "library",
            "shuffle_after": true,
            "destination": "battlefield",
            "enters_tapped_override": false,
            "count": {"minimum": 0, "maximum": 2},
            "selector": {"supertypes": ["basic"], "types": ["land"]}
        }));
        assert_eq!(
            lower_search_library_ext_w8(&ctx, &basic_untapped, &[], &mut derivs).unwrap(),
            Operation::Library {
                instruction: LibraryInstruction::Selection {
                    selection: LibrarySelection::SearchLibrary {
                        filter: LibraryCardFilter {
                            supertypes_all: vec!["basic".to_string()],
                            types_all: vec![CardType::Land],
                            ..LibraryCardFilter::default()
                        },
                        max_count: 2,
                        destination: LibrarySearchDestination::Battlefield,
                        reveal: false,
                    },
                },
            }
        );

        // Adjacent rejects: hand lacks explicit reveal, exile lacks destination variant, pre-v6
        let to_hand = parse_obj(json!({
            "op": "search",
            "zone": "library",
            "shuffle_after": true,
            "destination": "hand",
            "enters_tapped_override": false,
            "count": {"minimum": 0, "maximum": 1},
            "selector": {"supertypes": ["basic"], "types": ["land"]}
        }));
        assert!(
            lower_search_library_ext_w8(&ctx, &to_hand, &[], &mut derivs)
                .unwrap_err()
                .message
                .contains("reveal")
        );

        let partner = parse_obj(json!({
            "op": "search",
            "zone": "library",
            "shuffle_after": true,
            "destination": "hand",
            "optional": true,
            "searching_player": "$target.0",
            "count": {"minimum": 0, "maximum": 1},
            "selector": {"names": ["Ley Weaver"]}
        }));
        assert!(
            lower_search_library_ext_w8(&ctx, &partner, &[], &mut derivs)
                .unwrap_err()
                .message
                .contains("partner-with")
        );

        let target_player = parse_obj(json!({
            "op": "search",
            "zone": "library",
            "shuffle_after": true,
            "destination": "battlefield",
            "enters_tapped_override": true,
            "reveal": false,
            "schema_version": 21,
            "searching_player": "$target.0",
            "count": {"minimum": 1, "maximum": 1},
            "selector": {"supertypes": ["basic"], "types": ["land"]}
        }));
        assert!(
            lower_search_library_ext_w8(&ctx, &target_player, &[], &mut derivs)
                .unwrap_err()
                .message
                .contains("SearchTargetControllerBasic")
        );

        let mut ctx_v5 = LoweringContext::new(&record, &program, 5);
        ctx_v5.current_ability = Some(&ab);
        assert!(lower_search_library_ext_w8(&ctx_v5, &forest_tapped, &[], &mut derivs).is_err());

        // Spell terminal destinations validate strictly and fail closed honestly
        assert!(
            validate_spell_destination_ext_w8(
                &ctx,
                "stack",
                "resolve",
                true,
                "exile",
                "terminal-spell-self-exile-v1",
            )
            .unwrap_err()
            .message
            .contains("live_battlefield_source")
        );
        assert!(
            validate_spell_destination_ext_w8(
                &ctx,
                "stack",
                "resolve",
                true,
                "library",
                "terminal-spell-self-shuffle-v1",
            )
            .unwrap_err()
            .message
            .contains("LibraryPosition::Shuffle")
        );
        assert!(
            validate_spell_destination_ext_w8(
                &ctx_v5,
                "stack",
                "resolve",
                true,
                "exile",
                "terminal-spell-self-exile-v1",
            )
            .is_err()
        );
    }

    #[test]
    fn schedule_fixed_object_action_next_end_step_and_win_game_shapes() {
        let (record, program) = make_record_and_program();
        let ab = make_ability("resolve", "stack", &[], &[]);
        let mut ctx = LoweringContext::new(&record, &program, 6);
        ctx.current_ability = Some(&ab);
        let mut derivs = Vec::new();

        // Wired: next_end_step + bounce (Mangara's Blessing, Sakashima the Impostor)
        let sfoa_bounce_end = parse_obj(json!({
            "op": "schedule_fixed_object_action",
            "schema_version": 5,
            "action": "bounce",
            "object": "$source.zone_object",
            "timing": "next_end_step"
        }));
        assert_eq!(
            lower_schedule_fixed_object_action(&ctx, &sfoa_bounce_end, &[], &mut derivs).unwrap(),
            Operation::ScheduleDelayedTrigger {
                timing: DelayedScheduleTiming::NextEndStep,
                ability_id: "test:ab1:delayed:0".to_string(),
                bind_source: true,
            }
        );

        // Wired: next_end_step + sacrifice (Brackwater Elemental)
        let sfoa_sac_end = parse_obj(json!({
            "op": "schedule_fixed_object_action",
            "schema_version": 1,
            "action": "sacrifice",
            "object": "$source.zone_object",
            "timing": "next_end_step"
        }));
        assert_eq!(
            lower_schedule_fixed_object_action(&ctx, &sfoa_sac_end, &[], &mut derivs).unwrap(),
            Operation::ScheduleDelayedTrigger {
                timing: DelayedScheduleTiming::NextEndStep,
                ability_id: "test:ab1:delayed:0".to_string(),
                bind_source: true,
            }
        );

        // Missing AST: if_target_dies_this_turn timing (Together Forever / Saffi Eriksdotter / Kelsien)
        let sfoa_dies = parse_obj(json!({
            "op": "schedule_fixed_object_action",
            "schema_version": 9,
            "action": "return_to_owner_hand",
            "object": "$target.0",
            "timing": "if_target_dies_this_turn"
        }));
        assert!(
            lower_schedule_fixed_object_action(&ctx, &sfoa_dies, &[], &mut derivs)
                .unwrap_err()
                .message
                .contains("DelayedScheduleTiming")
        );

        // Missing AST: destroy / remove_counters on $source.zone_object (Cinder Wall, Clockwork Dragon)
        let sfoa_destroy = parse_obj(json!({
            "op": "schedule_fixed_object_action",
            "schema_version": 1,
            "action": "destroy",
            "object": "$source.zone_object",
            "timing": "end_of_combat"
        }));
        assert!(
            lower_schedule_fixed_object_action(&ctx, &sfoa_destroy, &[], &mut derivs)
                .unwrap_err()
                .message
                .contains("missing fixed-object action payload")
        );

        let sfoa_remove = parse_obj(json!({
            "op": "schedule_fixed_object_action",
            "schema_version": 2,
            "action": "remove_counters",
            "amount": 1,
            "counter": "+1/+1",
            "object": "$source.zone_object",
            "source": "$source",
            "timing": "end_of_combat"
        }));
        assert!(
            lower_schedule_fixed_object_action(&ctx, &sfoa_remove, &[], &mut derivs)
                .unwrap_err()
                .message
                .contains("missing fixed-object action payload")
        );

        // Schema v6 gate on schedule_fixed_object_action
        let mut ctx_v5 = LoweringContext::new(&record, &program, 5);
        ctx_v5.current_ability = Some(&ab);
        assert!(
            lower_schedule_fixed_object_action(&ctx_v5, &sfoa_bounce_end, &[], &mut derivs)
                .unwrap_err()
                .message
                .contains("schema_version >= 6")
        );

        // win_game: Mechanized Production & Coalition Victory fail closed cleanly on missing AST
        let win_mech = parse_obj(json!({
            "op": "win_game",
            "player": "$controller",
            "shared_artifact_name_win_threshold": 8
        }));
        assert!(
            lower_win_game(&ctx, &win_mech, &[], &mut derivs)
                .unwrap_err()
                .message
                .contains("Operation::WinGame")
        );

        let win_coalition = parse_obj(json!({
            "op": "win_game",
            "player": "$controller",
            "controlled_basic_land_and_creature_color_coverage_version": 1
        }));
        assert!(
            lower_win_game(&ctx, &win_coalition, &[], &mut derivs)
                .unwrap_err()
                .message
                .contains("Operation::WinGame")
        );

        // win_game rejects wrong player and pre-v6 schema
        let win_opp = parse_obj(json!({"op": "win_game", "player": "$opponent"}));
        assert!(
            lower_win_game(&ctx, &win_opp, &[], &mut derivs)
                .unwrap_err()
                .message
                .contains("$controller")
        );
        assert!(
            lower_win_game(&ctx_v5, &win_mech, &[], &mut derivs)
                .unwrap_err()
                .message
                .contains("schema_version >= 6")
        );
    }
}
