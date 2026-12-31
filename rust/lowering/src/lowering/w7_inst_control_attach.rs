// W7_HOOKLIST:
// - `lowering/continuous.rs::lower_conditional_receiver` -> `w7_inst_control_attach::lower_conditional_receiver_state_predicate` (schema v6+ ALL ObjectStatePredicate fields: equipped, enchanted, goaded, modified, monstrous, face_down, entered_this_turn, has_any_counter, counter_absence, counter_minimum / counter_name+minimum_counter_count; fail-closes attacking/blocking onto companion helper)
// - `lowering/continuous.rs::lower_conditional_receiver` -> `w7_inst_control_attach::lower_conditional_receiver_combat_state` (schema v6+ CombatStateFilter::Attacking / Nonattacking / Blocking; fail-closes blocking:false)
// - `lowering/continuous.rs::lower_type_operation` -> `w7_inst_control_attach::lower_attached_type_operation` (AttachedFormChange::AllCreatureTypes / AddCreatureSubtype / AddCardType / SetCardTypes; fail-closes subtypes/set_types & supertypes/add_types)
// - `lowering/instructions.rs` OPCODE_TABLE `"schedule_turn_skip"` -> `w7_inst_control_attach::lower_schedule_turn_skip` (strict controller next-turn count 1 -> Operation::SkipNextTurn; fail-closes draw/combat/untap boundaries & target players)
// - `lowering/instructions.rs::lower_grant_cast_permission` (`additional_land_plays`) -> `w7_inst_control_attach::lower_additional_land_play` (strict controller turn-duration count 1 -> Operation::AdditionalLandPlay; fail-closes targeted spells & non-controller)
// - `lowering/instructions.rs` OPCODE_TABLE `"give_control"` -> `w7_inst_control_attach::lower_give_control` (fail-closed pending Operation::GiveControl / recipient on Operation::GainControl)
// - `lowering/instructions.rs` OPCODE_TABLE `"exchange_permanent_control"` -> `w7_inst_control_attach::lower_exchange_permanent_control` (fail-closed pending Operation::ExchangePermanentControl)
// - `lowering/instructions.rs` OPCODE_TABLE `"restore_owner_control"` -> `w7_inst_control_attach::lower_restore_owner_control` (fail-closed pending Operation::RestoreOwnerControl)
// - `lowering/instructions.rs` OPCODE_TABLE `"control_next_turn"` -> `w7_inst_control_attach::lower_control_next_turn` (fail-closed pending Operation::ControlNextTurn)
// - `lowering/move_ops.rs` (`card.kind == "source_attachment"`) -> `w7_inst_control_attach::lower_move_source_attachment` (fail-closed pending Operation::MoveAttachedToOwnerZone)
// - `lowering/quantities.rs::parse_turn_metric` -> `w7_inst_control_attach::unrepresented_control_attach_turn_metric` (explicit diagnostics for 7 missing TurnMetric variants)
// - Wave 8M v6+ delegators: `lower_attached_characteristic_descriptor_v6`, `lower_source_base_stat_override_v6`, `audit_earlier_stage_creature_predicate_v6`, `classify_completed_fact_recipient_v6` (`w8_mod_base_stats`) and `is_source_attachment_card_v6`, `lower_source_attachment_card_v6` (`w8_source_attachment`); `w8_inst_control_ext` is unregistered and lacks existing `artifacts/` variants so it is not imported.
// - Gap report table: `w7_inst_control_attach::CONTROL_ATTACH_GAP_REPORT` (all 23 packet items from `w7_inst_control_attach.json`)

//! Wave 7M standalone lowering helpers and gap audit for `w7_inst_control_attach`
//! (23 packet items, total `dist = 242`).
//!
//! Covers control-changing opcodes, attached continuous forms, recipient
//! `state_predicate` lowering, `schedule_turn_skip`, `additional_land_plays`,
//! `move` with `source_attachment`, and the 7 unrepresented turn-history metrics
//! in this packet.
//!
//! Strict policy: zero `todo!`/`unimplemented!`, zero silent drops, zero
//! card-name dispatch. Only shapes representable verbatim on existing
//! `Operation`, `AttachedFormChange`, and `ObjectStatePredicate` variants are
//! accepted; all others fail closed with exact missing-variant diagnostics.

use serde_json::{Map, Value};

use _np_rules_native::game::artifacts::TokenDefinition;
use _np_rules_native::game::artifacts::action_targets::TargetRequirement;
use _np_rules_native::game::artifacts::continuous::AttachedFormChange;
use _np_rules_native::game::artifacts::instruction::{Operation, RecipientRef};
use _np_rules_native::game::artifacts::object_predicate::{
    CombatStateFilter, CounterMinimumFilter, ObjectStatePredicate,
};
use _np_rules_native::game::state::Zone;

use super::context::{
    LoweringContext,
    LoweringError,
    LoweringResult,
    exact_bool,
    exact_str,
    exact_u32,
    err,
    is_spell_source,
    str_field,
    as_u16,
};
use super::predicates::{normalize_counter_name, parse_card_type};
use super::w8_mod_base_stats::{
    AttachedCharacteristicSpec, AttachmentSourceForm, BaseStatOverrideSpec,
    CompletedFactRecipientSpec, EarlierStagePredicateAudit,
};

/// Structured gap row for the 23 items in `w7_inst_control_attach.json`.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub(super) struct ControlAttachGap {
    pub dist: u32,
    pub solo: u32,
    pub owner: &'static str,
    pub reason: &'static str,
    pub example: &'static str,
    pub status: &'static str,
    pub blocker: &'static str,
}

/// Complete audit table for all 23 items in `w7_inst_control_attach.json`.
pub(super) const CONTROL_ATTACH_GAP_REPORT: &[ControlAttachGap] = &[
    ControlAttachGap {
        dist: 72,
        solo: 45,
        owner: "lowering/instructions.rs",
        reason: "unrepresented stable attachment condition on recipient",
        example: "Weakstone",
        status: "existing_fields_lowered_v6",
        blocker: "All ObjectStatePredicate fields (equipped, enchanted, goaded, modified, monstrous, face_down, entered_this_turn, has_any_counter, counter_absence, counter_minimum / counter_name+minimum_counter_count) are lowered on v6+; attacking/blocking:true map via CombatStateFilter, while blocking:false lacks Nonblocking",
    },
    ControlAttachGap {
        dist: 38,
        solo: 25,
        owner: "lowering/instructions.rs",
        reason: "bound declaration rules require an attachment source",
        example: "Tanglewalker",
        status: "fail_closed_missing_variant",
        blocker: "continuous.rs::lower_bound_declaration_rules requires an attachment source and has no defending-player public-state condition variant",
    },
    ControlAttachGap {
        dist: 37,
        solo: 0,
        owner: "lowering/instructions.rs",
        reason: "unsupported attached characteristic descriptor or attachment form",
        example: "Witch's Mark",
        status: "fail_closed_missing_variant",
        blocker: "role-token attached static descriptor lacks admitted role-attachment wiring in continuous.rs",
    },
    ControlAttachGap {
        dist: 12,
        solo: 7,
        owner: "lowering/instructions.rs",
        reason: "unsupported effect instruction opcode `give_control`",
        example: "Donate",
        status: "fail_closed_missing_variant",
        blocker: "Operation::GainControl has no recipient player slot (27 corpus nodes require Operation::GiveControl or GainControl.recipient)",
    },
    ControlAttachGap {
        dist: 12,
        solo: 12,
        owner: "lowering/instructions.rs",
        reason: "schedule_turn_skip lacks its exact ordered controller body",
        example: "Fatigue",
        status: "lowered_controller_turn_only",
        blocker: "Operation::SkipNextTurn only skips a full controller turn (10 corpus nodes); draw/combat/untap boundaries and $target.0 fail closed",
    },
    ControlAttachGap {
        dist: 10,
        solo: 8,
        owner: "lowering/instructions.rs",
        reason: "unsupported effect instruction opcode `exchange_permanent_control`",
        example: "Vedalken Plotter",
        status: "fail_closed_missing_variant",
        blocker: "no Operation::ExchangePermanentControl variant exists (13 corpus nodes across scope kinds)",
    },
    ControlAttachGap {
        dist: 5,
        solo: 5,
        owner: "lowering/instructions.rs",
        reason: "unsupported attached type operation (subtypes, set_types)",
        example: "Darksteel Mutation",
        status: "fail_closed_missing_variant",
        blocker: "AttachedFormChange lacks SetCreatureSubtypes variant",
    },
    ControlAttachGap {
        dist: 5,
        solo: 5,
        owner: "lowering/instructions.rs",
        reason: "attached form needs one explicit creature subtype",
        example: "Stalactite Dagger",
        status: "lowered_via_attached_type_op",
        blocker: "single_subtype rejects multi-subtype add_types lists; AttachedFormChange::AddCreatureSubtype and AllCreatureTypes already exist",
    },
    ControlAttachGap {
        dist: 5,
        solo: 4,
        owner: "lowering/instructions.rs",
        reason: "unrepresented turn-history metric `controller_nonland_permanents_entered_this_turn`",
        example: "Grand Ball Guest",
        status: "fail_closed_missing_variant",
        blocker: "TurnMetric lacks NonlandPermanentsEntered variant",
    },
    ControlAttachGap {
        dist: 5,
        solo: 2,
        owner: "lowering/instructions.rs",
        reason: "unsupported attached type operation (supertypes, add_types)",
        example: "Glittering Frost",
        status: "fail_closed_missing_variant",
        blocker: "AttachedFormChange lacks AddSupertype variant (e.g. Snow)",
    },
    ControlAttachGap {
        dist: 5,
        solo: 4,
        owner: "lowering/instructions.rs",
        reason: "unrepresented turn-history metric `controls_a_greatest_power_creature`",
        example: "Primal Empathy",
        status: "fail_closed_missing_variant",
        blocker: "TurnMetric lacks ControlsGreatestPowerCreature variant",
    },
    ControlAttachGap {
        dist: 4,
        solo: 1,
        owner: "lowering/instructions.rs",
        reason: "unrepresented turn-history metric `controller_completed_a_dungeon`",
        example: "Nadaar, Selfless Paladin",
        status: "fail_closed_missing_variant",
        blocker: "TurnMetric lacks CompletedDungeon variant",
    },
    ControlAttachGap {
        dist: 4,
        solo: 3,
        owner: "lowering/instructions.rs",
        reason: "unsupported effect instruction opcode `restore_owner_control`",
        example: "Alicia Masters, Skilled Sculptor",
        status: "fail_closed_missing_variant",
        blocker: "no Operation::RestoreOwnerControl variant exists (4 corpus nodes: 3 creatures, 1 nontoken_permanents)",
    },
    ControlAttachGap {
        dist: 4,
        solo: 3,
        owner: "lowering/instructions.rs",
        reason: "additional_land_play lacks exact controller and turn-duration authority",
        example: "Enter the Unknown",
        status: "lowered_untargeted_spell_only",
        blocker: "Operation::AdditionalLandPlay requires untargeted spell + schema v6 + land.play.additional.turn_duration capability; targeted spells like Enter the Unknown fail closed",
    },
    ControlAttachGap {
        dist: 4,
        solo: 4,
        owner: "lowering/instructions.rs",
        reason: "`move` with `source_attachment` requires missing variant: MoveAttachedToOwnerZone",
        example: "Shattered Ego",
        status: "fail_closed_missing_variant",
        blocker: "no Operation::MoveAttachedToOwnerZone variant exists (4 corpus nodes: 3 hand, 1 library position=3)",
    },
    ControlAttachGap {
        dist: 3,
        solo: 2,
        owner: "lowering/instructions.rs",
        reason: "typed Enchant requires its exact printed Aura static declaration",
        example: "Daybreak Coronet",
        status: "fail_closed_missing_variant",
        blocker: "ability.static.enchant.typed.v2 with public_state.kind=creature_with_other_aura requires AuraEnchant schema extension",
    },
    ControlAttachGap {
        dist: 3,
        solo: 3,
        owner: "lowering/instructions.rs",
        reason: "unrepresented turn-history metric `controller_other_creatures_entered_this_turn`",
        example: "Bristlebane Outrider",
        status: "fail_closed_missing_variant",
        blocker: "TurnMetric lacks OtherCreaturesEntered variant",
    },
    ControlAttachGap {
        dist: 3,
        solo: 1,
        owner: "lowering/instructions.rs",
        reason: "unsupported effect instruction opcode `control_next_turn`",
        example: "Emrakul, the Promised End",
        status: "fail_closed_missing_variant",
        blocker: "no Operation::ControlNextTurn variant exists (3 corpus nodes)",
    },
    ControlAttachGap {
        dist: 3,
        solo: 0,
        owner: "lowering/instructions.rs",
        reason: "unrepresented turn-history metric `controller_has_enduring_story`",
        example: "Ori, Keeper of Songs",
        status: "fail_closed_missing_variant",
        blocker: "TurnMetric lacks HasEnduringStory variant",
    },
    ControlAttachGap {
        dist: 2,
        solo: 2,
        owner: "lowering/instructions.rs+modifiers",
        reason: "unsupported additional modifier fields for attached/paired grant contains unexpected extra fields",
        example: "Aettir and Priwen",
        status: "fail_closed_missing_variant",
        blocker: "Attached modifier base_stats_from_quantity + quantity.scope=defining_life_total has no QuantityModifier representation",
    },
    ControlAttachGap {
        dist: 2,
        solo: 2,
        owner: "lowering/instructions.rs",
        reason: "unrepresented turn-history metric `controller_committed_crime_this_turn`",
        example: "Slickshot Vault-Buster",
        status: "fail_closed_missing_variant",
        blocker: "TurnMetric lacks CommittedCrime variant",
    },
    ControlAttachGap {
        dist: 2,
        solo: 2,
        owner: "lowering/instructions.rs+modifiers",
        reason: "quantified attachment carries unrepresented modifier behavior",
        example: "Thran Power Suit",
        status: "fail_closed_missing_variant",
        blocker: "lower_quantified_attached rejects non-empty add_ability_fragments (e.g. ward generic_cost=2)",
    },
    ControlAttachGap {
        dist: 2,
        solo: 2,
        owner: "lowering/instructions.rs",
        reason: "unrepresented turn-history metric `controller_artifacts_entered_this_turn`",
        example: "Fixer, Techno Terror",
        status: "fail_closed_missing_variant",
        blocker: "TurnMetric lacks ArtifactsEntered variant",
    },
];

fn require_exact_keys(
    map: &Map<String, Value>,
    expected: &[&str],
    label: &str,
) -> LoweringResult<()> {
    if map.len() != expected.len() || !expected.iter().all(|k| map.contains_key(*k)) {
        return Err(err(format!(
            "{label} contains unexpected or missing fields"
        )));
    }
    Ok(())
}

fn require_allowed_keys(
    map: &Map<String, Value>,
    allowed: &[&str],
    label: &str,
) -> LoweringResult<()> {
    if let Some(key) = map.keys().find(|k| !allowed.contains(&k.as_str())) {
        return Err(err(format!("{label} contains unsupported field `{key}`")));
    }
    Ok(())
}

/// Strictly lowers a continuous recipient `state_predicate` onto the existing
/// [`ObjectStatePredicate`] fields on schema v6+.
///
/// Supports: `equipped`, `enchanted`, `goaded`, `modified`, `monstrous`,
/// `face_down`, `entered_this_turn: true`, `has_any_counter`,
/// `minimum_total_counter_count == 1`, `counter_absence`, `counter_minimum`,
/// and the `counter_name` + `minimum_counter_count` pair.
/// Rejects `attacking` and `blocking` (route those through
/// [`lower_conditional_receiver_combat_state`] onto
/// `ObjectPredicate::combat_state`) and any unknown or contradictory field.
pub(super) fn lower_conditional_receiver_state_predicate(
    state: &Map<String, Value>,
    schema_version: u16,
) -> LoweringResult<ObjectStatePredicate> {
    if schema_version < 6 {
        return Err(err(
            "recipient state_predicate lowering requires schema version 6+",
        ));
    }
    let mut out = ObjectStatePredicate {
        equipped: None,
        enchanted: None,
        goaded: None,
        entered_this_turn: None,
        modified: None,
        monstrous: None,
        face_down: None,
        suspended: None,
        has_any_counter: None,
        counter_absence: None,
        counter_minimum: None,
    };

    let mut min_total_one = false;
    let mut raw_counter_min: Option<&Value> = None;
    let mut raw_counter_name: Option<&Value> = None;
    let mut raw_min_counter_count: Option<&Value> = None;

    for (key, value) in state {
        if value.is_null() {
            continue;
        }
        match key.as_str() {
            "equipped" => {
                out.equipped = Some(exact_bool(value, "state_predicate.equipped")?);
            }
            "enchanted" => {
                out.enchanted = Some(exact_bool(value, "state_predicate.enchanted")?);
            }
            "goaded" => {
                out.goaded = Some(exact_bool(value, "state_predicate.goaded")?);
            }
            "modified" => {
                out.modified = Some(exact_bool(value, "state_predicate.modified")?);
            }
            "monstrous" => {
                out.monstrous = Some(exact_bool(value, "state_predicate.monstrous")?);
            }
            "face_down" => {
                out.face_down = Some(exact_bool(value, "state_predicate.face_down")?);
            }
            "entered_this_turn" => {
                if exact_bool(value, "state_predicate.entered_this_turn")? {
                    out.entered_this_turn = Some(true);
                }
            }
            "has_any_counter" => {
                out.has_any_counter = Some(exact_bool(value, "state_predicate.has_any_counter")?);
            }
            "minimum_total_counter_count" => {
                if exact_u32(value, "state_predicate.minimum_total_counter_count")? == 1 {
                    min_total_one = true;
                } else {
                    return Err(err(
                        "unrepresented stable attachment condition on recipient (minimum_total_counter_count)",
                    ));
                }
            }
            "counter_absence" => {
                let raw = exact_str(value, "state_predicate.counter_absence")?;
                out.counter_absence = Some(normalize_counter_name(raw)?);
            }
            "counter_minimum" => {
                raw_counter_min = Some(value);
            }
            "counter_name" => {
                raw_counter_name = Some(value);
            }
            "minimum_counter_count" => {
                raw_min_counter_count = Some(value);
            }
            "attacking" => {
                return Err(err(
                    "unrepresented stable attachment condition on recipient (`attacking` belongs on ObjectPredicate::combat_state via CombatStateFilter)",
                ));
            }
            "blocking" => {
                return Err(err(
                    "unrepresented stable attachment condition on recipient (`blocking` belongs on ObjectPredicate::combat_state via CombatStateFilter)",
                ));
            }
            other => {
                return Err(err(format!(
                    "unrepresented stable attachment condition on recipient (`{other}`)"
                )));
            }
        }
    }

    if min_total_one {
        if out.has_any_counter == Some(false) {
            return Err(err(
                "contradictory has_any_counter=false and minimum_total_counter_count=1 in state_predicate",
            ));
        }
        out.has_any_counter = Some(true);
    }

    out.counter_minimum = if let Some(cm) = raw_counter_min {
        if raw_counter_name.is_some() || raw_min_counter_count.is_some() {
            return Err(err(
                "state_predicate cannot combine counter_minimum with counter_name/minimum_counter_count",
            ));
        }
        let cm_map = cm
            .as_object()
            .ok_or_else(|| err("state_predicate.counter_minimum must be a mapping"))?;
        require_exact_keys(
            cm_map,
            &["counter_name", "minimum"],
            "state_predicate.counter_minimum",
        )?;
        let counter_name = normalize_counter_name(exact_str(
            &cm_map["counter_name"],
            "counter_minimum.counter_name",
        )?)?;
        let minimum = exact_u32(&cm_map["minimum"], "counter_minimum.minimum")?;
        Some(CounterMinimumFilter {
            counter_name,
            minimum,
        })
    } else if raw_counter_name.is_some() || raw_min_counter_count.is_some() {
        let name_val = raw_counter_name
            .ok_or_else(|| err("state_predicate minimum_counter_count requires counter_name"))?;
        let min_val = raw_min_counter_count
            .ok_or_else(|| err("state_predicate counter_name requires minimum_counter_count"))?;
        let counter_name =
            normalize_counter_name(exact_str(name_val, "state_predicate.counter_name")?)?;
        let minimum = exact_u32(min_val, "state_predicate.minimum_counter_count")?;
        Some(CounterMinimumFilter {
            counter_name,
            minimum,
        })
    } else {
        None
    };

    out.validate(&[Zone::Battlefield])
        .map_err(|e| err(e.to_string()))?;
    Ok(out)
}

/// Strictly lowers recipient `attacking` / `blocking` boolean fields from a
/// `state_predicate` onto the existing [`CombatStateFilter`] enum on schema v6+.
///
/// Rejects `blocking: false` because [`CombatStateFilter`] has no `Nonblocking`
/// variant, and rejects combining `attacking` and `blocking` simultaneously.
/// Callers remain responsible for validating any non-combat keys in `state` via
/// [`lower_conditional_receiver_state_predicate`] or rejecting unknown keys.
pub(super) fn lower_conditional_receiver_combat_state(
    state: &Map<String, Value>,
    schema_version: u16,
) -> LoweringResult<Option<CombatStateFilter>> {
    if schema_version < 6 {
        return Err(err(
            "recipient state_predicate combat_state lowering requires schema version 6+",
        ));
    }
    let attacking = match state.get("attacking").filter(|v| !v.is_null()) {
        Some(v) => Some(exact_bool(v, "state_predicate.attacking")?),
        None => None,
    };
    let blocking = match state.get("blocking").filter(|v| !v.is_null()) {
        Some(v) => Some(exact_bool(v, "state_predicate.blocking")?),
        None => None,
    };
    match (attacking, blocking) {
        (None, None) => Ok(None),
        (Some(true), None) => Ok(Some(CombatStateFilter::Attacking)),
        (Some(false), None) => Ok(Some(CombatStateFilter::Nonattacking)),
        (None, Some(true)) => Ok(Some(CombatStateFilter::Blocking)),
        (None, Some(false)) => Err(err(
            "unrepresented combat state `blocking: false`: CombatStateFilter lacks Nonblocking variant",
        )),
        (Some(_), Some(_)) => Err(err(
            "unrepresented combined `attacking` and `blocking` combat state filter",
        )),
    }
}

/// Strictly lowers an attached `type_operations` entry onto existing
/// [`AttachedFormChange`] variants.
///
/// Explicitly rejects `("subtypes", "set_types")` (unless the single sentinel
/// `"all_creature_types"`) and `("supertypes", "add_types")` with missing-variant
/// diagnostics.
pub(super) fn lower_attached_type_operation(
    operand: &Value,
) -> LoweringResult<Vec<AttachedFormChange>> {
    let map = operand
        .as_object()
        .ok_or_else(|| err("unsupported attached type operation"))?;
    require_exact_keys(
        map,
        &["field", "op", "values"],
        "unsupported attached type operation",
    )?;
    let field = exact_str(&map["field"], "type_op.field")?;
    let op = exact_str(&map["op"], "type_op.op")?;
    let values = map["values"]
        .as_array()
        .ok_or_else(|| err("attached type_op.values must be an array"))?;

    match (field, op) {
        ("subtypes", "add_all_creature_types" | "all_creature_types") => {
            Ok(vec![AttachedFormChange::AllCreatureTypes])
        }
        ("subtypes", "set_types")
            if values.len() == 1
                && values[0]
                    .as_str()
                    .is_some_and(|s| s.eq_ignore_ascii_case("all_creature_types")) =>
        {
            Ok(vec![AttachedFormChange::AllCreatureTypes])
        }
        ("subtypes", "add_types") => {
            if values.is_empty() {
                return Err(err(
                    "attached subtypes add_types requires at least one subtype",
                ));
            }
            let mut out = Vec::with_capacity(values.len());
            for val in values {
                let raw = exact_str(val, "subtype")?;
                if raw.trim().is_empty() || raw != raw.trim() {
                    return Err(err("unsupported attached creature subtype"));
                }
                out.push(AttachedFormChange::AddCreatureSubtype {
                    subtype: raw.to_lowercase(),
                });
            }
            Ok(out)
        }
        ("card_types", "add_types") => {
            if values.is_empty() {
                return Err(err(
                    "attached card_types add_types requires at least one card type",
                ));
            }
            let mut out = Vec::with_capacity(values.len());
            for val in values {
                let card_type = parse_card_type(&exact_str(val, "card_type")?.to_lowercase())?;
                out.push(AttachedFormChange::AddCardType { card_type });
            }
            Ok(out)
        }
        ("card_types", "set_types") => {
            if values.is_empty() {
                return Err(err(
                    "attached card_types set_types requires at least one card type",
                ));
            }
            let mut card_types = Vec::with_capacity(values.len());
            for val in values {
                let card_type = parse_card_type(&exact_str(val, "card_type")?.to_lowercase())?;
                if !card_types.contains(&card_type) {
                    card_types.push(card_type);
                }
            }
            Ok(vec![AttachedFormChange::SetCardTypes { card_types }])
        }
        ("subtypes", "set_types") => Err(err(
            "unsupported attached type operation (subtypes, set_types): missing AttachedFormChange::SetCreatureSubtypes",
        )),
        ("supertypes", "add_types") => Err(err(
            "unsupported attached type operation (supertypes, add_types): missing AttachedFormChange::AddSupertype",
        )),
        _ => Err(err(format!(
            "unsupported attached type operation ({field}, {op})"
        ))),
    }
}

/// Strictly lowers `schedule_turn_skip` onto [`Operation::SkipNextTurn`].
///
/// Matches the exact authority contract enforced by `effects/admission.rs`
/// (spell source, schema v5+, untargeted, `current_instruction_index == Some(1)`,
/// capability `turn.boundary.scheduled_skip`, `$controller`, `boundary == "turn"`,
/// `count == 1`, `scope == "next"`).
pub(super) fn lower_schedule_turn_skip(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if str_field(map, "op") != Some("schedule_turn_skip") {
        return Err(err("expected `schedule_turn_skip` opcode"));
    }
    require_exact_keys(map, &["op", "player", "spec"], "schedule_turn_skip")?;
    let spec = map["spec"]
        .as_object()
        .ok_or_else(|| err("schedule_turn_skip spec must be an object"))?;
    require_exact_keys(
        spec,
        &["boundary", "count", "scope"],
        "schedule_turn_skip.spec",
    )?;

    let player = str_field(map, "player").unwrap_or("");
    let boundary = str_field(spec, "boundary").unwrap_or("");
    let scope = str_field(spec, "scope").unwrap_or("");
    let count = as_u16(&spec["count"]);

    if boundary != "turn" {
        return Err(err(format!(
            "schedule_turn_skip boundary `{boundary}` requires missing step-skip variant (only `turn` is admitted)"
        )));
    }
    if player != "$controller" || count != Some(1) || scope != "next" {
        return Err(err(
            "schedule_turn_skip requires exact controller next-turn count 1",
        ));
    }
    if ctx.schema_version < 5
        || !is_spell_source(ctx)
        || !targets.is_empty()
        || ctx.current_instruction_index != Some(1)
        || !ctx.has_capability("turn.boundary.scheduled_skip")
    {
        return Err(err(
            "schedule_turn_skip lacks its exact ordered controller body",
        ));
    }
    Ok(Operation::SkipNextTurn {
        recipient: RecipientRef::Controller,
    })
}

/// Strictly lowers `grant_cast_permission` with `additional_land_plays` onto
/// [`Operation::AdditionalLandPlay`].
pub(super) fn lower_additional_land_play(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if str_field(map, "op") != Some("grant_cast_permission")
        || !map.contains_key("additional_land_plays")
    {
        return Err(err(
            "expected `grant_cast_permission` with `additional_land_plays`",
        ));
    }
    require_exact_keys(
        map,
        &["op", "additional_land_plays", "player", "schema_version"],
        "additional_land_play",
    )?;
    if ctx.schema_version < 6
        || !is_spell_source(ctx)
        || !targets.is_empty()
        || as_u16(&map["additional_land_plays"]) != Some(1)
        || str_field(map, "player") != Some("$controller")
        || as_u16(&map["schema_version"]) != Some(1)
        || !ctx.has_capability("land.play.additional.turn_duration")
    {
        return Err(err(
            "additional_land_play lacks exact controller and turn-duration authority",
        ));
    }
    Ok(Operation::AdditionalLandPlay)
}

/// Validated fail-closed handler for `give_control` (27 corpus nodes).
///
/// [`Operation::GainControl`] has no recipient player slot, so transferring
/// control to `$target.0` or a dynamic player selector requires a new variant.
pub(super) fn lower_give_control(
    _ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    _targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if str_field(map, "op") != Some("give_control") {
        return Err(err("expected `give_control` opcode"));
    }
    require_allowed_keys(
        map,
        &[
            "op",
            "card",
            "controller",
            "schema_version",
            "source",
            "source_control_reflexive",
        ],
        "give_control",
    )?;
    Err(err(
        "unsupported effect instruction opcode `give_control`: missing Operation::GiveControl (or recipient slot on Operation::GainControl)",
    ))
}

/// Validated fail-closed handler for `exchange_permanent_control` (19 corpus occurrences, 14 cards).
pub(super) fn lower_exchange_permanent_control(
    _ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    _targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if str_field(map, "op") != Some("exchange_permanent_control") {
        return Err(err("expected `exchange_permanent_control` opcode"));
    }
    require_allowed_keys(
        map,
        &[
            "op",
            "left",
            "right",
            "schema_version",
            "scope",
            "source_turn_up_control_exchange",
        ],
        "exchange_permanent_control",
    )?;
    let scope = str_field(map, "scope")
        .or_else(|| {
            map.contains_key("source_turn_up_control_exchange")
                .then_some("source_turn_up_control_exchange")
        })
        .unwrap_or("unknown");
    Err(err(format!(
        "unsupported effect instruction opcode `exchange_permanent_control` (scope `{scope}`): missing Operation::ExchangePermanentControl"
    )))
}

/// Validated fail-closed handler for `restore_owner_control` (4 corpus nodes).
pub(super) fn lower_restore_owner_control(
    _ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    _targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if str_field(map, "op") != Some("restore_owner_control") {
        return Err(err("expected `restore_owner_control` opcode"));
    }
    require_exact_keys(
        map,
        &["op", "schema_version", "scope", "source"],
        "restore_owner_control",
    )?;
    let scope = str_field(map, "scope").unwrap_or("unknown");
    Err(err(format!(
        "unsupported effect instruction opcode `restore_owner_control` (scope `{scope}`): missing Operation::RestoreOwnerControl"
    )))
}

/// Validated fail-closed handler for `control_next_turn` (3 corpus nodes).
pub(super) fn lower_control_next_turn(
    _ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    _targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if str_field(map, "op") != Some("control_next_turn") {
        return Err(err("expected `control_next_turn` opcode"));
    }
    require_allowed_keys(
        map,
        &[
            "op",
            "player",
            "source",
            "turn_control_lifetime_version",
            "turn_control_compensation_version",
        ],
        "control_next_turn",
    )?;
    Err(err(
        "unsupported effect instruction opcode `control_next_turn`: missing Operation::ControlNextTurn",
    ))
}

/// Validated fail-closed handler for `move` with `card.kind == "source_attachment"` (4 corpus nodes).
pub(super) fn lower_move_source_attachment(
    _ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    _targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if str_field(map, "op") != Some("move") {
        return Err(err("expected `move` opcode"));
    }
    let card = map
        .get("card")
        .and_then(Value::as_object)
        .ok_or_else(|| err("`move` source_attachment requires an object `card`"))?;
    if str_field(card, "kind") != Some("source_attachment") {
        return Err(err("expected `card.kind == \"source_attachment\"`"));
    }
    let destination = str_field(map, "destination").unwrap_or("unknown");
    Err(err(format!(
        "`move` with `source_attachment` (destination `{destination}`) requires missing variant: MoveAttachedToOwnerZone"
    )))
}

/// Returns an explicit fail-closed diagnostic for the 7 unrepresented
/// turn-history metrics belonging to the `w7_inst_control_attach` packet.
pub(super) fn unrepresented_control_attach_turn_metric(name: &str) -> Option<LoweringError> {
    let missing = match name {
        "controller_nonland_permanents_entered_this_turn" => "TurnMetric::NonlandPermanentsEntered",
        "controls_a_greatest_power_creature" => "TurnMetric::ControlsGreatestPowerCreature",
        "controller_completed_a_dungeon" => "TurnMetric::CompletedDungeon",
        "controller_other_creatures_entered_this_turn" => "TurnMetric::OtherCreaturesEntered",
        "controller_has_enduring_story" => "TurnMetric::HasEnduringStory",
        "controller_committed_crime_this_turn" => "TurnMetric::CommittedCrime",
        "controller_artifacts_entered_this_turn" => "TurnMetric::ArtifactsEntered",
        _ => return None,
    };
    Some(err(format!(
        "unrepresented turn-history metric `{name}`: missing `{missing}`"
    )))
}

// ---------------------------------------------------------------------------
// Wave 8M schema-v6-gated delegators into registered W8 submodules
// ---------------------------------------------------------------------------

/// Schema-v6-gated delegator for non-printed attached characteristic descriptors
/// (`continuous.attached.fixed-characteristics.v1`).
pub(super) fn lower_attached_characteristic_descriptor_v6(
    ctx: &LoweringContext<'_>,
    handler: &Value,
    source_form: AttachmentSourceForm,
) -> LoweringResult<AttachedCharacteristicSpec> {
    super::w8_mod_base_stats::validate_attached_characteristic_handler(
        ctx.schema_version,
        handler,
        source_form,
    )
}

/// Schema-v6-gated delegator for `apply_source_characteristics_until_end_of_turn`
/// `base_power` / `base_toughness` override parsing.
pub(super) fn lower_source_base_stat_override_v6(
    ctx: &LoweringContext<'_>,
    instruction: &Value,
) -> LoweringResult<BaseStatOverrideSpec> {
    super::w8_mod_base_stats::parse_source_base_stat_override(ctx.schema_version, instruction)
}

/// Schema-v6-gated delegator auditing whether a recipient predicate can be
/// narrowed losslessly to `Creature` before Layer 7c.
pub(super) fn audit_earlier_stage_creature_predicate_v6(
    ctx: &LoweringContext<'_>,
    predicate: &Value,
    is_pure_pt_modifier: bool,
) -> LoweringResult<EarlierStagePredicateAudit> {
    super::w8_mod_base_stats::audit_earlier_stage_creature_predicate(
        ctx.schema_version,
        predicate,
        is_pure_pt_modifier,
    )
}

/// Schema-v6-gated delegator classifying Layer 6 completed-characteristic
/// dependencies on live continuous recipients.
pub(super) fn classify_completed_fact_recipient_v6(
    ctx: &LoweringContext<'_>,
    handler: &Value,
) -> LoweringResult<CompletedFactRecipientSpec> {
    super::w8_mod_base_stats::classify_completed_fact_recipient(ctx.schema_version, handler)
}

/// Fast predicate delegating `card.kind == "source_attachment"` detection to
/// `w8_source_attachment`.
pub(super) fn is_source_attachment_card_v6(map: &Map<String, Value>) -> bool {
    super::w8_source_attachment::is_source_attachment_card(map)
}

/// Schema-v6-gated fail-closed delegator for the 6 Wave 8 `source_attachment`
/// opcodes pending `Operation::*Attached` variants in `artifacts/instruction.rs`.
pub(super) fn lower_source_attachment_card_v6(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 6 {
        return Err(err(
            "source_attachment `card` instruction requires schema_version >= 6",
        ));
    }
    super::w8_source_attachment::lower_source_attachment_card_gap_w8(ctx, map, targets, derivatives)
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::lowering::input::{AbilityIR, CardProgram, CardRecord, FaceIR};
    use _np_rules_native::game::artifacts::CardType;
    use _np_rules_native::game::artifacts::object_predicate::ObjectPredicate;
    use _np_rules_native::game::state::Zone;
    use serde_json::json;

    fn make_ctx_data(
        event: &str,
        active_zone: &str,
        capabilities: &[&str],
        effects: Vec<Value>,
    ) -> (CardRecord, CardProgram) {
        let ability = AbilityIR {
            ability_id: "test:0".to_string(),
            event: event.to_string(),
            active_zone: active_zone.to_string(),
            capability_dependencies: capabilities.iter().map(|s| (*s).to_string()).collect(),
            effects,
            ..Default::default()
        };
        let record = CardRecord {
            oracle_id: "w7m-test".to_string(),
            name: "Test Card".to_string(),
            layout: "normal".to_string(),
            type_line: "Sorcery".to_string(),
            mana_cost: Some("{1}{U}".to_string()),
            commander_legal: true,
            ..Default::default()
        };
        let program = CardProgram {
            oracle_id: "w7m-test".to_string(),
            oracle_source_hash: "0".repeat(64),
            rulings_source_hash: "0".repeat(64),
            fingerprint: "0".repeat(64),
            trust_level: "trusted".to_string(),
            faces: vec![FaceIR {
                face_id: "front".to_string(),
                type_line: record.type_line.clone(),
                ..Default::default()
            }],
            abilities: vec![ability],
            ..Default::default()
        };
        (record, program)
    }

    fn as_map(v: &Value) -> &Map<String, Value> {
        v.as_object().expect("test json must be object")
    }

    #[test]
    fn gap_report_contains_all_23_packet_items() {
        assert_eq!(CONTROL_ATTACH_GAP_REPORT.len(), 23);
        let total_dist: u32 = CONTROL_ATTACH_GAP_REPORT.iter().map(|g| g.dist).sum();
        assert_eq!(total_dist, 242);
    }

    #[test]
    fn receiver_state_predicate_accepts_existing_fields_and_rejects_missing() {
        let ok_val = json!({
            "equipped": true,
            "enchanted": true,
            "goaded": false,
            "modified": true,
            "monstrous": false,
            "face_down": false,
            "entered_this_turn": true,
            "minimum_total_counter_count": 1,
            "counter_absence": " Stun ",
            "counter_name": "+1/+1",
            "minimum_counter_count": 2,
            "attacking": null
        });
        let sp = lower_conditional_receiver_state_predicate(as_map(&ok_val), 6).unwrap();
        assert_eq!(sp.equipped, Some(true));
        assert_eq!(sp.enchanted, Some(true));
        assert_eq!(sp.goaded, Some(false));
        assert_eq!(sp.modified, Some(true));
        assert_eq!(sp.monstrous, Some(false));
        assert_eq!(sp.face_down, Some(false));
        assert_eq!(sp.entered_this_turn, Some(true));
        assert_eq!(sp.has_any_counter, Some(true));
        assert_eq!(sp.counter_absence.as_deref(), Some("stun"));
        assert_eq!(
            sp.counter_minimum,
            Some(CounterMinimumFilter {
                counter_name: "+1/+1".to_string(),
                minimum: 2,
            })
        );

        let cm_obj = json!({
            "counter_minimum": { "counter_name": "Loyalty", "minimum": 3 }
        });
        assert_eq!(
            lower_conditional_receiver_state_predicate(as_map(&cm_obj), 6)
                .unwrap()
                .counter_minimum,
            Some(CounterMinimumFilter {
                counter_name: "loyalty".to_string(),
                minimum: 3,
            })
        );

        // Schema < 6 rejected.
        assert!(lower_conditional_receiver_state_predicate(as_map(&ok_val), 5).is_err());

        // `attacking` / `blocking` are rejected here (routed to CombatStateFilter).
        let attacking = json!({ "attacking": true });
        assert!(
            lower_conditional_receiver_state_predicate(as_map(&attacking), 6)
                .unwrap_err()
                .to_string()
                .contains("CombatStateFilter")
        );
        let blocking = json!({ "blocking": true });
        assert!(
            lower_conditional_receiver_state_predicate(as_map(&blocking), 6)
                .unwrap_err()
                .to_string()
                .contains("CombatStateFilter")
        );

        // Incomplete / conflicting counter constraints fail closed.
        let lone_name = json!({ "counter_name": "+1/+1" });
        assert!(lower_conditional_receiver_state_predicate(as_map(&lone_name), 6).is_err());
        let conflict_any = json!({
            "has_any_counter": false,
            "minimum_total_counter_count": 1
        });
        assert!(lower_conditional_receiver_state_predicate(as_map(&conflict_any), 6).is_err());
        let conflict_abs = json!({
            "counter_absence": "+1/+1",
            "counter_name": "+1/+1",
            "minimum_counter_count": 1
        });
        assert!(lower_conditional_receiver_state_predicate(as_map(&conflict_abs), 6).is_err());
        let conflict_both = json!({
            "counter_minimum": { "counter_name": "+1/+1", "minimum": 1 },
            "counter_name": "+1/+1",
            "minimum_counter_count": 1
        });
        assert!(lower_conditional_receiver_state_predicate(as_map(&conflict_both), 6).is_err());
    }

    #[test]
    fn receiver_combat_state_accepts_existing_filters_and_rejects_nonblocking() {
        let atk = json!({ "attacking": true });
        assert_eq!(
            lower_conditional_receiver_combat_state(as_map(&atk), 6).unwrap(),
            Some(CombatStateFilter::Attacking)
        );
        let non_atk = json!({ "attacking": false });
        assert_eq!(
            lower_conditional_receiver_combat_state(as_map(&non_atk), 6).unwrap(),
            Some(CombatStateFilter::Nonattacking)
        );
        let blk = json!({ "blocking": true });
        assert_eq!(
            lower_conditional_receiver_combat_state(as_map(&blk), 6).unwrap(),
            Some(CombatStateFilter::Blocking)
        );
        let none = json!({ "enchanted": true });
        assert_eq!(
            lower_conditional_receiver_combat_state(as_map(&none), 6).unwrap(),
            None
        );
        let non_blk = json!({ "blocking": false });
        assert!(
            lower_conditional_receiver_combat_state(as_map(&non_blk), 6)
                .unwrap_err()
                .to_string()
                .contains("Nonblocking")
        );
        let both = json!({ "attacking": true, "blocking": true });
        assert!(lower_conditional_receiver_combat_state(as_map(&both), 6).is_err());
        assert!(lower_conditional_receiver_combat_state(as_map(&atk), 5).is_err());
    }

    #[test]
    fn attached_type_operation_accepts_existing_variants_and_rejects_missing() {
        let all_types = json!({
            "field": "subtypes",
            "op": "set_types",
            "values": ["all_creature_types"]
        });
        assert_eq!(
            lower_attached_type_operation(&all_types).unwrap(),
            vec![AttachedFormChange::AllCreatureTypes]
        );

        let multi_add = json!({
            "field": "subtypes",
            "op": "add_types",
            "values": ["Advisor", "Goblin"]
        });
        assert_eq!(
            lower_attached_type_operation(&multi_add).unwrap(),
            vec![
                AttachedFormChange::AddCreatureSubtype {
                    subtype: "advisor".to_string()
                },
                AttachedFormChange::AddCreatureSubtype {
                    subtype: "goblin".to_string()
                },
            ]
        );

        let card_type_add = json!({
            "field": "card_types",
            "op": "add_types",
            "values": ["Artifact"]
        });
        assert_eq!(
            lower_attached_type_operation(&card_type_add).unwrap(),
            vec![AttachedFormChange::AddCardType {
                card_type: CardType::Artifact
            }]
        );

        // Darksteel Mutation shape fails closed.
        let set_subtypes = json!({
            "field": "subtypes",
            "op": "set_types",
            "values": ["Insect"]
        });
        assert!(
            lower_attached_type_operation(&set_subtypes)
                .unwrap_err()
                .to_string()
                .contains("SetCreatureSubtypes")
        );

        // Glittering Frost shape fails closed.
        let add_supertype = json!({
            "field": "supertypes",
            "op": "add_types",
            "values": ["Snow"]
        });
        assert!(
            lower_attached_type_operation(&add_supertype)
                .unwrap_err()
                .to_string()
                .contains("AddSupertype")
        );
    }

    #[test]
    fn schedule_turn_skip_accepts_controller_turn_and_rejects_adjacent() {
        let ok = json!({
            "op": "schedule_turn_skip",
            "player": "$controller",
            "spec": { "boundary": "turn", "count": 1, "scope": "next" }
        });
        let (rec, prog) = make_ctx_data(
            "resolve",
            "stack",
            &["turn.boundary.scheduled_skip"],
            vec![json!({"op": "draw", "count": 4}), ok.clone()],
        );
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(1);
        let mut derivs = Vec::new();

        assert_eq!(
            lower_schedule_turn_skip(&ctx, as_map(&ok), &[], &mut derivs).unwrap(),
            Operation::SkipNextTurn {
                recipient: RecipientRef::Controller
            }
        );

        // Fatigue (`boundary: "draw"`, `$target.0`) fails closed.
        let fatigue = json!({
            "op": "schedule_turn_skip",
            "player": "$target.0",
            "spec": { "boundary": "draw", "count": 1, "scope": "next" }
        });
        assert!(
            lower_schedule_turn_skip(
                &ctx,
                as_map(&fatigue),
                &[TargetRequirement::Player],
                &mut derivs
            )
            .unwrap_err()
            .to_string()
            .contains("step-skip")
        );

        // Wrong instruction index fails closed.
        let ctx_idx0 = base
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        assert!(lower_schedule_turn_skip(&ctx_idx0, as_map(&ok), &[], &mut derivs).is_err());

        // Stray target fails closed.
        assert!(
            lower_schedule_turn_skip(&ctx, as_map(&ok), &[TargetRequirement::Player], &mut derivs)
                .is_err()
        );
    }

    #[test]
    fn additional_land_play_accepts_untargeted_spell_and_rejects_adjacent() {
        let ok = json!({
            "op": "grant_cast_permission",
            "additional_land_plays": 1,
            "player": "$controller",
            "schema_version": 1
        });
        let (rec, prog) = make_ctx_data(
            "resolve",
            "stack",
            &["land.play.additional.turn_duration"],
            vec![ok.clone()],
        );
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        let mut derivs = Vec::new();

        assert_eq!(
            lower_additional_land_play(&ctx, as_map(&ok), &[], &mut derivs).unwrap(),
            Operation::AdditionalLandPlay
        );

        // Targeted spell (e.g. Enter the Unknown) fails closed.
        assert!(
            lower_additional_land_play(
                &ctx,
                as_map(&ok),
                &[TargetRequirement::Object {
                    predicate: ObjectPredicate {
                        zones: vec![Zone::Battlefield],
                        ..Default::default()
                    },
                }],
                &mut derivs
            )
            .is_err()
        );

        // Schema < 6 fails closed.
        let base_v5 = LoweringContext::new(&rec, &prog, 5);
        let ctx_v5 = base_v5
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        assert!(lower_additional_land_play(&ctx_v5, as_map(&ok), &[], &mut derivs).is_err());

        // Extra field fails closed.
        let extra = json!({
            "op": "grant_cast_permission",
            "additional_land_plays": 1,
            "player": "$controller",
            "schema_version": 1,
            "extra": true
        });
        assert!(lower_additional_land_play(&ctx, as_map(&extra), &[], &mut derivs).is_err());
    }

    #[test]
    fn fail_closed_control_and_attachment_opcodes_report_missing_variants() {
        let (rec, prog) = make_ctx_data("resolve", "stack", &[], vec![]);
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        let mut derivs = Vec::new();

        let donate = json!({
            "op": "give_control",
            "card": "$target.1",
            "controller": "$target.0",
            "schema_version": 1,
            "source": "$source"
        });
        assert!(
            lower_give_control(&ctx, as_map(&donate), &[], &mut derivs)
                .unwrap_err()
                .to_string()
                .contains("GiveControl")
        );

        let yes_man = json!({
            "op": "give_control",
            "card": "$source.zone_object",
            "controller": "$target.0",
            "schema_version": 5,
            "source": "$source",
            "source_control_reflexive": { "kind": "reflexive_trigger_program", "schema_version": 2 }
        });
        assert!(
            lower_give_control(&ctx, as_map(&yes_man), &[], &mut derivs)
                .unwrap_err()
                .to_string()
                .contains("GiveControl")
        );

        let plotter = json!({
            "op": "exchange_permanent_control",
            "left": "$target.0",
            "right": "$target.1",
            "schema_version": 1,
            "scope": "controller_and_opponent_land"
        });
        assert!(
            lower_exchange_permanent_control(&ctx, as_map(&plotter), &[], &mut derivs)
                .unwrap_err()
                .to_string()
                .contains("ExchangePermanentControl")
        );

        let chromeshell = json!({
            "op": "exchange_permanent_control",
            "left": "$target.0",
            "right": "$target.1",
            "schema_version": 1,
            "source_turn_up_control_exchange": 1
        });
        let chromeshell_err =
            lower_exchange_permanent_control(&ctx, as_map(&chromeshell), &[], &mut derivs)
                .unwrap_err()
                .to_string();
        assert!(chromeshell_err.contains("ExchangePermanentControl"));
        assert!(chromeshell_err.contains("source_turn_up_control_exchange"));

        let exchange_unknown = json!({
            "op": "exchange_permanent_control",
            "left": "$target.0",
            "right": "$target.1",
            "schema_version": 1,
            "unexpected_field": true
        });
        assert!(
            lower_exchange_permanent_control(&ctx, as_map(&exchange_unknown), &[], &mut derivs)
                .unwrap_err()
                .to_string()
                .contains("unsupported field `unexpected_field`")
        );

        let alicia = json!({
            "op": "restore_owner_control",
            "schema_version": 1,
            "scope": "creatures",
            "source": "$source"
        });
        assert!(
            lower_restore_owner_control(&ctx, as_map(&alicia), &[], &mut derivs)
                .unwrap_err()
                .to_string()
                .contains("RestoreOwnerControl")
        );

        let emrakul = json!({
            "op": "control_next_turn",
            "player": "$target.0",
            "turn_control_lifetime_version": 1
        });
        assert!(
            lower_control_next_turn(&ctx, as_map(&emrakul), &[], &mut derivs)
                .unwrap_err()
                .to_string()
                .contains("ControlNextTurn")
        );

        let shattered = json!({
            "op": "move",
            "card": {
                "kind": "source_attachment",
                "relation": "enchanted_object",
                "required_card_type": "creature",
                "schema_version": 1
            },
            "destination": "library",
            "position": 3
        });
        assert!(
            lower_move_source_attachment(&ctx, as_map(&shattered), &[], &mut derivs)
                .unwrap_err()
                .to_string()
                .contains("MoveAttachedToOwnerZone")
        );

        for name in [
            "controller_nonland_permanents_entered_this_turn",
            "controls_a_greatest_power_creature",
            "controller_completed_a_dungeon",
            "controller_other_creatures_entered_this_turn",
            "controller_has_enduring_story",
            "controller_committed_crime_this_turn",
            "controller_artifacts_entered_this_turn",
        ] {
            assert!(unrepresented_control_attach_turn_metric(name).is_some());
        }
        assert!(unrepresented_control_attach_turn_metric("spells_cast_this_turn").is_none());
    }

    #[test]
    fn w8_mod_base_stats_and_source_attachment_delegators_gate_v6() {
        let (rec, prog) = make_ctx_data("activate", "battlefield", &[], vec![]);
        let base_v6 = LoweringContext::new(&rec, &prog, 6);
        let ctx_v6 = base_v6.for_ability(&prog.abilities[0]).unwrap();
        let base_v5 = LoweringContext::new(&rec, &prog, 5);
        let ctx_v5 = base_v5.for_ability(&prog.abilities[0]).unwrap();
        let mut derivs = Vec::new();

        let attached_handler = json!({
            "handler_id": super::super::w8_mod_base_stats::HANDLER_ATTACHED_FIXED,
            "schema_version": 1,
            "event": "characteristics.evaluate",
            "condition": null,
            "modifier": {
                "add_abilities": [],
                "add_ability_fragments": [],
                "add_rules_text": null,
                "base_power": 1,
                "base_toughness": 1,
                "color_operations": [],
                "power": 0,
                "quantity": null,
                "quantity_power": null,
                "quantity_toughness": null,
                "remove_abilities": [],
                "remove_all_abilities": false,
                "toughness": 0,
                "type_operations": []
            }
        });
        assert!(
            lower_attached_characteristic_descriptor_v6(
                &ctx_v5,
                &attached_handler,
                AttachmentSourceForm::RoleAuraToken,
            )
            .is_err()
        );
        assert!(
            lower_attached_characteristic_descriptor_v6(
                &ctx_v6,
                &attached_handler,
                AttachmentSourceForm::RoleAuraToken,
            )
            .unwrap()
            .sets_base_pt()
        );

        let base_stat_op = json!({
            "op": super::super::w8_mod_base_stats::OP_APPLY_SOURCE_CHARS_EOT,
            "card": "$source",
            "base_power": 4,
            "base_toughness": 4,
            "power": 0,
            "toughness": 0,
            "set_card_types": ["creature"],
            "set_subtypes": ["elemental"],
            "set_colors": [],
            "keywords": ["flying"]
        });
        assert!(lower_source_base_stat_override_v6(&ctx_v5, &base_stat_op).is_err());
        assert!(
            lower_source_base_stat_override_v6(&ctx_v6, &base_stat_op)
                .unwrap()
                .grants_creature_type()
        );

        let pred = json!({ "subtypes_all": ["elf"] });
        assert!(audit_earlier_stage_creature_predicate_v6(&ctx_v5, &pred, true).is_err());
        assert_eq!(
            audit_earlier_stage_creature_predicate_v6(&ctx_v6, &pred, true)
                .unwrap()
                .kind,
            super::super::w8_mod_base_stats::EarlierStagePredicateKind::LosslessSubtypeNarrowing
        );

        let completed_handler = json!({
            "handler_id": super::super::w8_mod_base_stats::HANDLER_ANTHEM_V2,
            "schema_version": 1,
            "event": "characteristics.evaluate",
            "condition": { "predicate": { "keywords_all": ["flying"] } },
            "modifier": {}
        });
        assert!(classify_completed_fact_recipient_v6(&ctx_v5, &completed_handler).is_err());
        assert!(
            classify_completed_fact_recipient_v6(&ctx_v6, &completed_handler)
                .unwrap()
                .requires_layer6_snapshot
        );

        let tap_attached = json!({
            "op": "tap",
            "card": {
                "kind": "source_attachment",
                "relation": "enchanted_object",
                "required_card_type": "permanent",
                "schema_version": 2
            }
        });
        assert!(is_source_attachment_card_v6(as_map(&tap_attached)));
        assert!(!is_source_attachment_card_v6(as_map(&base_stat_op)));
        assert!(
            lower_source_attachment_card_v6(&ctx_v5, as_map(&tap_attached), &[], &mut derivs)
                .is_err()
        );
        assert_eq!(
            lower_source_attachment_card_v6(&ctx_v6, as_map(&tap_attached), &[], &mut derivs)
                .unwrap(),
            Operation::TapSourceAttachment {
                relation: _np_rules_native::game::artifacts::instruction::SourceAttachmentRelation::EnchantedObject,
                unattach_equipment: false,
            }
        );
    }
}
