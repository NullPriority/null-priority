//! Attached type changes, recipient state/combat predicate lowering,
//! `source_attachment` move/delegators, `w8_mod_base_stats` delegators,
//! and the `w7_inst_control_attach` gap audit table.
//!
//! Moved verbatim from `lowering/w7_inst_control_attach.rs`.

use serde_json::{Map, Value};

use _np_rules_native::game::artifacts::TokenDefinition;
use _np_rules_native::game::artifacts::action_targets::TargetRequirement;
use _np_rules_native::game::artifacts::continuous::AttachedFormChange;
use _np_rules_native::game::artifacts::instruction::Operation;
use _np_rules_native::game::artifacts::object_predicate::{
    CombatStateFilter, CounterMinimumFilter, ObjectStatePredicate,
};
use _np_rules_native::game::state::Zone;

use crate::lowering::context::{
    LoweringContext, LoweringError, LoweringResult, err, exact_bool, exact_str, exact_u32,
    str_field,
};
use crate::lowering::predicates::{normalize_counter_name, parse_card_type};
use crate::lowering::continuous::attachment::base_stats::{AttachedCharacteristicSpec, AttachmentSourceForm, BaseStatOverrideSpec, CompletedFactRecipientSpec, EarlierStagePredicateAudit};

/// Structured gap row for the 23 items in `w7_inst_control_attach.json`.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub(crate) struct ControlAttachGap {
    pub(crate) dist: u32,
    pub(crate) solo: u32,
    pub(crate) owner: &'static str,
    pub(crate) reason: &'static str,
    pub(crate) example: &'static str,
    pub(crate) status: &'static str,
    pub(crate) blocker: &'static str,
}

/// Complete audit table for all 23 items in `w7_inst_control_attach.json`.
pub(crate) const CONTROL_ATTACH_GAP_REPORT: &[ControlAttachGap] = &[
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

pub(crate) fn require_exact_keys(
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
pub(crate) fn lower_conditional_receiver_state_predicate(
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
        other_aura: false,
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
pub(crate) fn lower_conditional_receiver_combat_state(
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

/// Strictly lowers an attached `type_operations` entry onto
/// [`AttachedFormChange`] variants, including creature subtype replacement/removal
/// and supertype additions.
pub(crate) fn lower_attached_type_operation(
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
        ("subtypes", "set_types") => {
            if values.is_empty() {
                return Err(err(
                    "attached subtypes set_types requires at least one subtype",
                ));
            }
            let mut subtypes = Vec::with_capacity(values.len());
            for val in values {
                let raw = exact_str(val, "subtype")?;
                if raw.trim().is_empty() || raw != raw.trim() {
                    return Err(err("unsupported attached creature subtype"));
                }
                let normalized = raw.to_ascii_lowercase();
                if !subtypes.contains(&normalized) {
                    subtypes.push(normalized);
                }
            }
            Ok(vec![AttachedFormChange::SetCreatureSubtypes { subtypes }])
        }
        ("subtypes", "remove_types") => {
            if values.is_empty() {
                return Err(err(
                    "attached subtypes remove_types requires at least one subtype",
                ));
            }
            let mut subtypes = Vec::with_capacity(values.len());
            for val in values {
                let raw = exact_str(val, "subtype")?;
                if raw.trim().is_empty() || raw != raw.trim() {
                    return Err(err("unsupported attached creature subtype"));
                }
                let normalized = raw.to_ascii_lowercase();
                if !subtypes.contains(&normalized) {
                    subtypes.push(normalized);
                }
            }
            Ok(vec![AttachedFormChange::RemoveCreatureSubtypes {
                subtypes,
            }])
        }
        ("supertypes", "add_types") => {
            if values.is_empty() {
                return Err(err(
                    "attached supertypes add_types requires at least one supertype",
                ));
            }
            let mut out = Vec::with_capacity(values.len());
            for val in values {
                let raw = exact_str(val, "supertype")?;
                if raw.trim().is_empty() || raw != raw.trim() {
                    return Err(err("unsupported attached supertype"));
                }
                let supertype = raw.to_ascii_lowercase();
                if !matches!(
                    supertype.as_str(),
                    "legendary" | "snow" | "world" | "basic"
                ) {
                    return Err(err(format!(
                        "unsupported attached supertype {raw:?}"
                    )));
                }
                out.push(AttachedFormChange::AddSupertype { supertype });
            }
            Ok(out)
        }
        _ => Err(err(format!(
            "unsupported attached type operation ({field}, {op})"
        ))),
    }
}

/// Validated fail-closed handler for `move` with `card.kind == "source_attachment"` (4 corpus nodes).
pub(crate) fn lower_move_source_attachment(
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
pub(crate) fn unrepresented_control_attach_turn_metric(name: &str) -> Option<LoweringError> {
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
pub(crate) fn lower_attached_characteristic_descriptor_v6(
    ctx: &LoweringContext<'_>,
    handler: &Value,
    source_form: AttachmentSourceForm,
) -> LoweringResult<AttachedCharacteristicSpec> {
    crate::lowering::continuous::attachment::base_stats::validate_attached_characteristic_handler(
        ctx.schema_version,
        handler,
        source_form,
    )
}

/// Schema-v6-gated delegator for `apply_source_characteristics_until_end_of_turn`
/// `base_power` / `base_toughness` override parsing.
pub(crate) fn lower_source_base_stat_override_v6(
    ctx: &LoweringContext<'_>,
    instruction: &Value,
) -> LoweringResult<BaseStatOverrideSpec> {
    crate::lowering::continuous::attachment::base_stats::parse_source_base_stat_override(ctx.schema_version, instruction)
}

/// Schema-v6-gated delegator auditing whether a recipient predicate can be
/// narrowed losslessly to `Creature` before Layer 7c.
pub(crate) fn audit_earlier_stage_creature_predicate_v6(
    ctx: &LoweringContext<'_>,
    predicate: &Value,
    is_pure_pt_modifier: bool,
) -> LoweringResult<EarlierStagePredicateAudit> {
    crate::lowering::continuous::attachment::base_stats::audit_earlier_stage_creature_predicate(
        ctx.schema_version,
        predicate,
        is_pure_pt_modifier,
    )
}

/// Schema-v6-gated delegator classifying Layer 6 completed-characteristic
/// dependencies on live continuous recipients.
pub(crate) fn classify_completed_fact_recipient_v6(
    ctx: &LoweringContext<'_>,
    handler: &Value,
) -> LoweringResult<CompletedFactRecipientSpec> {
    crate::lowering::continuous::attachment::base_stats::classify_completed_fact_recipient(ctx.schema_version, handler)
}

/// Fast predicate delegating `card.kind == "source_attachment"` detection to
/// `w8_source_attachment`.
pub(crate) fn is_source_attachment_card_v6(map: &Map<String, Value>) -> bool {
    crate::lowering::attachments::source_source_attachment::is_source_attachment_card(map)
}

/// Schema-v6-gated fail-closed delegator for the 6 Wave 8 `source_attachment`
/// opcodes pending `Operation::*Attached` variants in `artifacts/instruction.rs`.
pub(crate) fn lower_source_attachment_card_v6(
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
    crate::lowering::attachments::source_source_attachment::lower_source_attachment_card_gap_w8(ctx, map, targets, derivatives)
}

#[cfg(test)]
mod tests {
    use super::*;
    use _np_rules_native::game::artifacts::CardType;
    use crate::lowering::input::{AbilityIR, CardProgram, CardRecord, FaceIR};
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

        // Darksteel Mutation / Noggle the Mind shape lowers to SetCreatureSubtypes.
        let set_subtypes = json!({
            "field": "subtypes",
            "op": "set_types",
            "values": ["Insect", "insect"]
        });
        assert_eq!(
            lower_attached_type_operation(&set_subtypes).unwrap(),
            vec![AttachedFormChange::SetCreatureSubtypes {
                subtypes: vec!["insect".to_string()],
            }]
        );

        // Creature subtype removal lowers to RemoveCreatureSubtypes.
        let remove_subtypes = json!({
            "field": "subtypes",
            "op": "remove_types",
            "values": ["Elf", "Human", "elf"]
        });
        assert_eq!(
            lower_attached_type_operation(&remove_subtypes).unwrap(),
            vec![AttachedFormChange::RemoveCreatureSubtypes {
                subtypes: vec!["elf".to_string(), "human".to_string()],
            }]
        );

        // Glittering Frost / On Serra's Wings shape lowers to AddSupertype.
        let add_supertype = json!({
            "field": "supertypes",
            "op": "add_types",
            "values": ["Snow"]
        });
        assert_eq!(
            lower_attached_type_operation(&add_supertype).unwrap(),
            vec![AttachedFormChange::AddSupertype {
                supertype: "snow".to_string(),
            }]
        );

        // Unsupported supertype and empty subtype ops fail closed.
        let bad_supertype = json!({
            "field": "supertypes",
            "op": "add_types",
            "values": ["Ongoing"]
        });
        assert!(lower_attached_type_operation(&bad_supertype).is_err());
        let empty_set = json!({
            "field": "subtypes",
            "op": "set_types",
            "values": []
        });
        assert!(lower_attached_type_operation(&empty_set).is_err());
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
            "handler_id": crate::lowering::continuous::attachment::base_stats::HANDLER_ATTACHED_FIXED,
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
            "op": crate::lowering::continuous::attachment::base_stats::OP_APPLY_SOURCE_CHARS_EOT,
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
            crate::lowering::continuous::attachment::base_stats::EarlierStagePredicateKind::LosslessSubtypeNarrowing
        );

        let completed_handler = json!({
            "handler_id": crate::lowering::continuous::attachment::base_stats::HANDLER_ANTHEM_V2,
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
