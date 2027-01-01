//! Library selection, impulse access, and fail-closed library-selection gap validators
//! extracted verbatim from w9_scry_surveil_mill.rs.

use serde_json::{Map, Value};

use _np_rules_native::game::artifacts::action_targets::TargetRequirement;
use _np_rules_native::game::artifacts::instruction::{Operation, RecipientRef};
use _np_rules_native::game::artifacts::instruction_path::EffectCondition;
use _np_rules_native::game::artifacts::quantity::{
    AmountExpr, BoundAmountRef, ObjectRead, PublicCondition, QueryDomain, QueryQuantity,
};
use _np_rules_native::game::artifacts::object_predicate::{MAX_ANY_OF_BRANCHES, ObjectPredicate};
use _np_rules_native::game::artifacts::{
    ApnapAction, ApnapSelection, ApnapZone, CardType, ImpulseDuration, LibraryInstruction,
    LibraryRestDestination, LibrarySelection,
    LibrarySelectionMax, MillPlayer, RemainderOrder, RevealUntilSelectedDestination,
    RevealUntilSelection, TokenDefinition, VariableSelectedDestination, VariableSelectionPolicy,
};
use _np_rules_native::game::state::Zone;

use crate::lowering::context::{
    LoweringContext, LoweringResult, as_u16, err, exact_keys, is_spell_source, str_field,
};
use crate::lowering::predicates::lower_object_predicate_ext;
use super::top_order::{
    as_positive_u16, parse_count_or_dynamic_gap, require_exact_keys, require_library_event_zone,
};

const FILTERED_LOOK_OPCODE: &str = "p2_b6_02_recruitment_officer";
const FILTERED_LOOK_LINE: &str = concat!(
    "{3}{W}: Look at the top four cards of your library. You may reveal a creature card with ",
    "mana value 3 or less from among them and put it into your hand. Put the rest on the bottom ",
    "of your library in a random order."
);

/// Exact legacy activation body and same-face print evidence. The pinned
/// activation catalog supplies payment when its duplicate declaration is absent.
pub(crate) fn printed_paid_library_lookup(
    ctx: &LoweringContext<'_>,
    ability: &crate::lowering::input::AbilityIR,
) -> bool {
    ctx.schema_version == 6
        && ability.event == "activate" && ability.active_zone == "battlefield"
        && ability.cost_schema.is_none() && ability.target_schema.is_none()
        && ability.modes.is_empty() && !ability.requires_arbiter && ability.trust_level == "trusted"
        && ability.has_capability("activated.recruitment_officer.look_four_reveal_creature_mv_le_3_to_hand")
        && ability.effects == [serde_json::json!({
            "op": FILTERED_LOOK_OPCODE, "p2_b6_02_version": 1, "player": "$controller"
        })]
        && ctx.is_current_face(ability)
        && ctx.face.is_some_and(|face| ability.source_line()
            .and_then(|line| line.checked_sub(1))
            .and_then(|line| face.oracle_text.lines().nth(line as usize)) == Some(FILTERED_LOOK_LINE))
}

pub(crate) fn lower_printed_paid_library_lookup(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    let ability = ctx.current_ability.ok_or_else(|| err("missing filtered library activation"))?;
    if !printed_paid_library_lookup(ctx, ability) || !targets.is_empty()
        || ctx.has_instruction_children() || ctx.current_instruction_index != Some(0)
        || ability.effects.first().and_then(Value::as_object) != Some(map)
    {
        return Err(err("filtered library activation requires its exact untargeted lookup"));
    }
    use _np_rules_native::game::artifacts::object_predicate::ManaValueFilter;
    Ok(Operation::Library {
        instruction: LibraryInstruction::Selection {
            selection: LibrarySelection::TopFilteredToHandAndRest {
                look_count: 4, minimum: 0, maximum: 1,
                predicate: ObjectPredicate {
                    zones: vec![Zone::Library], types_all: vec![CardType::Creature],
                    mana_value: Some(ManaValueFilter::AtMost(3)), ..ObjectPredicate::default()
                },
                rest: LibraryRestDestination::Bottom, random_remainder: true,
                selected_reveal: true, public_reveal: false,
            },
        },
    })
}

/// Any player may sacrifice a land, in turn order, to put the source on top.
pub(crate) fn lower_any_player_land_sacrifice(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    const LABEL: &str = "etb_any_player_sac_land_top_library";
    require_exact_keys(map, &["op", LABEL, "etb_any_player_sac_land_top_library_version"], LABEL)?;
    let domain = map[LABEL].as_object().ok_or_else(|| err("land sacrifice requires an object"))?;
    require_exact_keys(domain, &["controller", "permanent_type"], LABEL)?;
    if ctx.schema_version < 6
        || !targets.is_empty()
        || map["etb_any_player_sac_land_top_library_version"].as_u64() != Some(1)
        || str_field(domain, "controller") != Some("$controller")
        || str_field(domain, "permanent_type") != Some("land")
        || !ctx.current_ability.is_some_and(|ability| {
            ability.event == "permanent.enter.self" && ability.active_zone == "battlefield"
        })
    {
        return Err(err("land sacrifice requires the untargeted self-entry source and a land domain"));
    }
    let selection = ApnapSelection {
        players: RecipientRef::AllPlayers,
        zone: ApnapZone::Battlefield,
        predicate: ObjectPredicate {
            zones: vec![Zone::Battlefield],
            types_all: vec![CardType::Land],
            ..Default::default()
        },
        count: 1,
        count_expr: None,
        alternative_discard: None,
        minimum: Some(0),
        hidden: false,
        action: ApnapAction::FirstLandSacrificeTopSource,
    };
    selection.validate().map_err(|error| err(error.detail))?;
    Ok(Operation::ChooseCardsApnap { selection })
}

pub(in crate::lowering::instructions) fn lower_artifact_scaled_library_selection(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    use crate::lowering::activations::{matches_printed_legacy_activation, printed_activation_line};
    use _np_rules_native::game::artifacts::{ControllerRelation};
    use _np_rules_native::game::artifacts::quantity::QueryReduction;
    let ability = ctx.current_ability.ok_or_else(|| err("missing library selection source"))?;
    let raw = serde_json::json!({"op":"p2_b3_30_muzzio_look_x","p2_b3_30_version":1,"player":"$controller"});
    if !matches_printed_legacy_activation(ctx, ability, &raw, "activation.muzzio.look_x_put_artifact")
        || !ability.has_capability("permanent.tap.effect") || Some(map) != raw.as_object()
        || !targets.is_empty() || ctx.current_instruction_index != Some(0) || ctx.has_instruction_children()
        || printed_activation_line(ctx, ability) != Some(concat!(
            "{3}{U}, {T}: Look at the top X cards of your library, where X is the greatest mana value among artifacts you control. ",
            "You may put an artifact card from among them onto the battlefield. Put the rest on the bottom of your library in any order."))
    {
        return Err(err("artifact-scaled private selection requires its exact printed activation"));
    }
    let instruction = LibraryInstruction::VariableSelection {
        look_count: AmountExpr::PublicQuery { read: ObjectRead::Current, quantity: QueryQuantity {
            domain: QueryDomain::Battlefield, reduction: QueryReduction::MaximumManaValue,
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield], controller: ControllerRelation::ContextController,
                types_all: vec![CardType::Artifact], ..ObjectPredicate::default()
            },
        }},
        minimum: 0, maximum: LibrarySelectionMax::Fixed(1),
        predicate_groups: vec![vec![ObjectPredicate {
            zones: vec![Zone::Library], types_all: vec![CardType::Artifact], ..ObjectPredicate::default()
        }]],
        selection_policy: VariableSelectionPolicy::UpToMatching,
        selected_destination: VariableSelectedDestination::Battlefield,
        entry_tapped: false, public_reveal: false, selected_reveal: false,
        remainder_destination: LibraryRestDestination::Bottom,
        remainder_order: RemainderOrder::ControllerChosen,
    };
    instruction.clone().validate().map_err(|error| err(error.detail))?;
    Ok(Operation::Library { instruction })
}

const FIXED_LIBRARY_SELECTION_KEYS: &[&str] = &[
    "op",
    "player",
    "look_count",
    "minimum",
    "maximum",
    "predicate_groups",
    "selection_policy",
    "remainder_destination",
    "remainder_order",
    "public_reveal",
    "selected_reveal",
];

const FIXED_LIBRARY_SELECTION_SV_KEYS: &[&str] = &[
    "op",
    "player",
    "look_count",
    "minimum",
    "maximum",
    "predicate_groups",
    "selection_policy",
    "remainder_destination",
    "remainder_order",
    "public_reveal",
    "selected_reveal",
    "schema_version",
];

fn lower_predicate_group(
    raw_group: &Value,
    schema_version: u16,
    label: &str,
) -> LoweringResult<ObjectPredicate> {
    let group = raw_group
        .as_array()
        .ok_or_else(|| err(format!("fixed_library_selection {label} must be an array")))?;
    if group.is_empty() {
        return Err(err(format!(
            "fixed_library_selection {label} must be non-empty"
        )));
    }
    if group.len() > MAX_ANY_OF_BRANCHES {
        return Err(err(format!(
            "fixed_library_selection {label} length {} exceeds MAX_ANY_OF_BRANCHES ({MAX_ANY_OF_BRANCHES})",
            group.len()
        )));
    }
    let mut branches = Vec::with_capacity(group.len());
    for raw_pred in group {
        let pred = lower_object_predicate_ext(
            raw_pred,
            Some(&[Zone::Library]),
            None,
            None,
            schema_version,
            true,
            true,
            false,
        )?;
        branches.push(pred);
    }
    let predicate = if branches.len() == 1 {
        branches.pop().expect("checked len == 1")
    } else {
        ObjectPredicate {
            zones: vec![Zone::Library],
            any_of: branches,
            ..ObjectPredicate::default()
        }
    };
    predicate
        .validate()
        .map_err(|e| err(format!("invalid filtered library predicate: {e}")))?;
    Ok(predicate)
}

fn lower_filtered_predicate_groups(
    raw_groups: &Value,
    schema_version: u16,
) -> LoweringResult<ObjectPredicate> {
    let groups = raw_groups
        .as_array()
        .ok_or_else(|| err("fixed_library_selection predicate_groups must be an array"))?;
    if groups.len() != 1 {
        return Err(err(format!(
            "fixed_library_selection requires exactly 1 predicate group (got {})",
            groups.len()
        )));
    }
    lower_predicate_group(&groups[0], schema_version, "predicate group")
}

fn lower_optional_slot_predicates(
    raw_groups: &Value,
    schema_version: u16,
) -> LoweringResult<Vec<ObjectPredicate>> {
    let groups = raw_groups
        .as_array()
        .ok_or_else(|| err("fixed_library_selection predicate_groups must be an array"))?;
    if groups.is_empty() {
        return Err(err(
            "fixed_library_selection `optional_slots` predicate_groups must be non-empty",
        ));
    }
    let mut slot_predicates = Vec::with_capacity(groups.len());
    for group in groups {
        slot_predicates.push(lower_predicate_group(
            group,
            schema_version,
            "optional_slots predicate group",
        )?);
    }
    Ok(slot_predicates)
}

// ============================================================================
// Closed handlers representable on existing LibraryInstruction / LibrarySelection
// ============================================================================

/// Lower `fixed_library_selection` using [`LibrarySelection::TopToHand`],
/// [`LibrarySelection::TopToHandAndRest`],
/// [`LibrarySelection::TopFilteredToHandAndRest`],
/// [`LibrarySelection::TopAllMatchingToHandAndRest`],
/// [`LibrarySelection::TopOptionalSlotsToHandAndRest`],
/// [`LibrarySelection::TopToHandAndTop`], or
/// [`LibrarySelection::TopOptionalGraveyard`].
///
/// In schema v6, controller-scoped selection does not require
/// `targets.is_empty()` so targeted multi-clause spells like *Ral's Outburst*,
/// *Prophetic Bolt*, *Creative Outburst*, and *Sarkhan's Dragonfire* lower
/// cleanly. Schema v5 retains the untargeted resolving-spell contract.
pub(crate) fn lower_fixed_library_selection(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 5 {
        return Err(err(
            "fixed_library_selection requires an untargeted V5+ ability",
        ));
    }
    let untap_life_reveal = ctx.current_ability.is_some_and(|ability| {
        map.get("life_loss").and_then(Value::as_str) == Some("revealed_top_mana_value")
            && map.get("schema_version").and_then(Value::as_u64) == Some(13)
            && ["library.select.fixed_controller", "life.change.effect", "trigger.effect.fixed_event",
                "trigger.event.normalized_public_action"].iter().all(|cap| ctx.has_capability(cap))
            && crate::lowering::triggers::tap_mana::is_self_tap_transition(ctx.schema_version, ability, false)
    });
    if ctx.schema_version >= 6 {
        if !untap_life_reveal {
            require_library_event_zone(ctx, "fixed_library_selection")?;
        }
    } else if !targets.is_empty() || !is_spell_source(ctx) {
        return Err(err(
            "fixed_library_selection requires an untargeted V5+ resolving spell",
        ));
    }

    if map.get("life_loss").is_some() && map.get("schema_version").and_then(Value::as_u64) == Some(13)
    {
        require_exact_keys(map, &["op", "player", "schema_version", "life_loss"], "fixed_library_selection")?;
        if ctx.schema_version < 6
            || !targets.is_empty()
            || str_field(map, "player") != Some("$controller")
            || str_field(map, "life_loss") != Some("revealed_top_mana_value")
            || !ctx.current_ability.is_some_and(|ability| {
                (matches!(ability.event.as_str(), "step.begin" | "step.upkeep") || untap_life_reveal)
                    && ability.active_zone == "battlefield"
                    && ability.effects.len() == 1
                    && ability.modes.is_empty()
            })
            || ctx.instruction_child_depth != 0
        {
            return Err(err("reveal and lose life requires the controller's untargeted upkeep frame"));
        }
        return Ok(Operation::Library { instruction: LibraryInstruction::RevealTopToHandLoseManaValue });
    }

    use _np_rules_native::game::artifacts::RevealedTopLife;
    let life_result = match (map.get("schema_version").and_then(Value::as_u64),
        str_field(map, "life_gain"), str_field(map, "life_result"))
    {
        (Some(13), Some("revealed_top_mana_value"), None) =>
            Some(("life_gain", "damage.dealt.self", RevealedTopLife::ControllerGain)),
        (Some(31), None, Some("lose_life_each_opponent")) =>
            Some(("life_result", "damage.dealt", RevealedTopLife::OpponentsLose)),
        (Some(31), None, Some("drain_each_opponent")) =>
            Some(("life_result", "step.begin", RevealedTopLife::OpponentsLoseControllerGains)),
        _ => None,
    };
    if let Some((field, event, result)) = life_result {
        require_exact_keys(map, &["op", "player", "schema_version", field], "fixed_library_selection")?;
        if ctx.schema_version < 6 || !targets.is_empty() || str_field(map, "player") != Some("$controller")
            || ctx.instruction_child_depth != 0 || ctx.current_mode.is_some()
            || !ctx.current_ability.is_some_and(|ability| {
                ability.active_zone == "battlefield" && ability.event == event && ability.effects.len() == 1
            })
        {
            return Err(err("reveal and apply life requires its untargeted damage or upkeep frame"));
        }
        return Ok(Operation::Library { instruction: LibraryInstruction::RevealTopToHandLife { result } });
    }

    if map == serde_json::json!({
        "op":"fixed_library_selection","player":"$context.defending_player","schema_version":62
    }).as_object().unwrap() {
        if ctx.schema_version < 6 || !targets.is_empty() || ctx.instruction_child_depth != 0
            || !ctx.has_capability("library.reveal.defending_player_land_hand")
            || !ctx.current_ability.is_some_and(|ability| {
                matches!(ability.event.as_str(), "creature.attacks" | "permanent.attack.self")
                    && ability.active_zone == "battlefield" && ability.effects.len() == 1
            })
        {
            return Err(err("defending player reveal requires its single source attack"));
        }
        return Ok(Operation::Library { instruction: LibraryInstruction::RevealDefendingTopLandToHand });
    }
    if map == serde_json::json!({
        "op":"fixed_library_selection","player":"$controller","schema_version":44
    }).as_object().unwrap() {
        if ctx.schema_version < 6 || !targets.is_empty() || ctx.instruction_child_depth != 0
            || !ctx.has_capability("library.reveal.top_creature_or_optional_graveyard")
            || !ctx.current_ability.is_some_and(|ability| {
                ability.event == "activate" && ability.active_zone == "battlefield"
                    && ability.effects.len() == 1 && ability.modes.is_empty()
            })
        {
            return Err(err("reveal top creature or graveyard requires its untargeted battlefield activation"));
        }
        return Ok(Operation::Library { instruction: LibraryInstruction::Selection {
            selection: LibrarySelection::RevealTopCreatureToHandOtherwiseMayGraveyard,
        }});
    }
    if map.get("schema_version").and_then(Value::as_u64) == Some(8)
        && str_field(map,"remainder_destination") == Some("optional_bottom")
    {
        let exact = serde_json::json!({
            "entry_tapped":true,"look_count":1,"maximum":1,"minimum":0,"op":"fixed_library_selection",
            "player":"$controller","predicate_groups":[[{"colors_all":[],"colors_any":[],"controller":null,
                "exclude_ref":null,"excluded_types":[],"include_phased_out":false,"keywords_all":[],
                "known_to_actor":null,"owner":null,"subtypes_all":[],"supertypes_all":[],"tapped":null,"token":null,
                "types_all":["land"],"types_any":[],"zones":["library"]}]],
            "public_reveal":false,"remainder_destination":"optional_bottom","remainder_order":"chosen",
            "schema_version":8,"selected_destination":"battlefield","selected_reveal":false,
            "selection_policy":"up_to_matching"
        });
        if ctx.schema_version < 6 || !targets.is_empty() || ctx.instruction_child_depth != 0
            || ctx.current_mode.is_some() || exact.as_object() != Some(map)
            || !ctx.has_capability("library.select.battlefield_controller")
            || !ctx.has_capability("library.select.fixed_controller") || !ctx.has_capability("zone.entry.tapped_state")
            || !ctx.current_ability.is_some_and(|ability| ability.event == "activate"
                && ability.active_zone == "battlefield" && ability.target_schema.is_none()
                && ability.effects.as_slice() == [exact])
        {
            return Err(err("private top land or bottom requires the exact battlefield activation"));
        }
        return Ok(Operation::Library { instruction:LibraryInstruction::Selection {
            selection:LibrarySelection::TopLandTappedOrBottom,
        }});
    }
    // Fail closed with explicit gap messages on known extended corpus fields.
    for (field, reason) in [
        (
            "selected_destination",
            "fixed_library_selection non-hand `selected_destination` (hideaway/battlefield) is unrepresented on LibrarySelection",
        ),
        (
            "mana_value_limit",
            "fixed_library_selection `mana_value_limit` is unrepresented on LibrarySelection",
        ),
        (
            "nonland_source",
            "fixed_library_selection `nonland_source` is unrepresented on LibrarySelection",
        ),
        (
            "life_loss",
            "fixed_library_selection `life_loss` followup is unrepresented on LibrarySelection",
        ),
        (
            "life_gain",
            "fixed_library_selection `life_gain` followup is unrepresented on LibrarySelection",
        ),
        (
            "life_result",
            "fixed_library_selection `life_result` followup is unrepresented on LibrarySelection",
        ),
        (
            "entry_counter",
            "fixed_library_selection `entry_counter` is unrepresented on LibrarySelection",
        ),
        (
            "hand_subtype",
            "fixed_library_selection `hand_subtype` is unrepresented on LibrarySelection",
        ),
    ] {
        if map.contains_key(field) {
            if ctx.schema_version >= 6 {
                let _ =
                    crate::lowering::instructions::library_hand::selection_lib_impulsive::parse_fixed_library_selection(map, ctx.schema_version)
                        .map_err(|e| err(format!("{reason} (v6 spec validation: {e})")))?;
            }
            return Err(err(reason));
        }
    }

    let has_base_keys = exact_keys(map, FIXED_LIBRARY_SELECTION_KEYS);
    let has_sv_keys = ctx.schema_version >= 6 && exact_keys(map, FIXED_LIBRARY_SELECTION_SV_KEYS);
    if !has_base_keys && !has_sv_keys {
        let key_err =
            require_exact_keys(map, FIXED_LIBRARY_SELECTION_KEYS, "fixed_library_selection")
                .unwrap_err();
        if ctx.schema_version >= 6 {
            let spec =
                crate::lowering::instructions::library_hand::selection_lib_impulsive::parse_fixed_library_selection(map, ctx.schema_version)?;
            let detail = match spec {
                crate::lowering::instructions::library_hand::selection_lib_impulsive::FixedLibrarySelectionSpec::Selection(core) => format!(
                    "fixed_library_selection v6 extended shape (schema_version={:?}, policy={:?}, selected_destination={:?}, remainder_destination={:?}) is unrepresented on LibrarySelection",
                    core.schema_version,
                    core.selection_policy,
                    core.selected_destination,
                    core.remainder_destination
                ),
                crate::lowering::instructions::library_hand::selection_lib_impulsive::FixedLibrarySelectionSpec::TopReveal(top) => format!(
                    "fixed_library_selection top-reveal variant (schema_version={}, player={}) is unrepresented on LibrarySelection",
                    top.schema_version, top.player
                ),
            };
            return Err(err(detail));
        }
        return Err(key_err);
    }
    if has_sv_keys {
        let sv = as_u16(&map["schema_version"]);
        if !matches!(sv, Some(6) | Some(15))
            || str_field(map, "remainder_destination") != Some("optional_graveyard")
        {
            return Err(err(format!(
                "fixed_library_selection schema_version {sv:?} with remainder_destination {:?} is unrepresented on LibrarySelection",
                str_field(map, "remainder_destination")
            )));
        }
    }
    if str_field(map, "player") != Some("$controller") {
        if ctx.schema_version >= 6 {
            let _ =
                crate::lowering::instructions::library_hand::selection_lib_impulsive::parse_fixed_library_selection(map, ctx.schema_version)?;
        }
        return Err(err(
            "fixed_library_selection requires `$controller` (non-controller player is unrepresented on LibrarySelection)",
        ));
    }

    let look_count = as_positive_u16(&map["look_count"])
        .ok_or_else(|| err("fixed_library_selection look_count must be positive u16"))?;
    let minimum = as_u16(&map["minimum"])
        .ok_or_else(|| err("fixed_library_selection minimum must be u16"))?;
    let maximum = as_positive_u16(&map["maximum"])
        .ok_or_else(|| err("fixed_library_selection maximum must be positive u16"))?;
    if minimum > maximum || maximum > look_count {
        return Err(err(
            "fixed_library_selection bounds must satisfy minimum <= maximum <= look_count",
        ));
    }

    let raw_remainder_dest = str_field(map, "remainder_destination")
        .ok_or_else(|| err("fixed_library_selection requires string `remainder_destination`"))?;

    let random_remainder = match str_field(map, "remainder_order") {
        Some("chosen") => false,
        Some("random") => true,
        Some(other) => {
            return Err(err(format!(
                "fixed_library_selection unsupported remainder_order `{other}`"
            )));
        }
        None => {
            return Err(err(
                "fixed_library_selection requires string `remainder_order`",
            ));
        }
    };

    let public_reveal = map["public_reveal"]
        .as_bool()
        .ok_or_else(|| err("fixed_library_selection public_reveal must be a boolean"))?;
    let selected_reveal = map["selected_reveal"]
        .as_bool()
        .ok_or_else(|| err("fixed_library_selection selected_reveal must be a boolean"))?;

    let policy = str_field(map, "selection_policy")
        .ok_or_else(|| err("fixed_library_selection requires string `selection_policy`"))?;

    let selection = match raw_remainder_dest {
        "optional_graveyard" => {
            if ctx.schema_version < 6 {
                return Err(err(
                    "fixed_library_selection TopOptionalGraveyard requires schema version 6+",
                ));
            }
            if policy != "up_to_matching"
                || minimum != 0
                || maximum != 1
                || random_remainder
                || public_reveal
            {
                return Err(err(
                    "fixed_library_selection `optional_graveyard` shape is outside the closed TopOptionalGraveyard contract",
                ));
            }
            let predicate =
                lower_filtered_predicate_groups(&map["predicate_groups"], ctx.schema_version)?;
            LibrarySelection::TopOptionalGraveyard {
                look_count,
                predicate,
                selected_reveal,
            }
        }
        "library_top_then_bottom" | "library_top" => {
            if ctx.schema_version < 6 {
                return Err(err(
                    "fixed_library_selection TopToHandAndTop requires schema version 6+",
                ));
            }
            if policy != "fixed_any"
                || minimum == 0
                || minimum != maximum
                || map["predicate_groups"].as_array().map(Vec::len) != Some(0)
                || public_reveal
                || selected_reveal
                || random_remainder
            {
                return Err(err(
                    "fixed_library_selection `library_top` / `library_top_then_bottom` shape is outside the closed TopToHandAndTop contract",
                ));
            }
            let take_top = if raw_remainder_dest == "library_top_then_bottom" {
                if look_count != minimum.saturating_add(2) {
                    return Err(err(format!(
                        "fixed_library_selection `library_top_then_bottom` requires look_count == minimum + 2 (got look_count={look_count}, minimum={minimum})"
                    )));
                }
                1
            } else {
                if look_count <= minimum {
                    return Err(err(format!(
                        "fixed_library_selection `library_top` requires look_count > minimum (got look_count={look_count}, minimum={minimum})"
                    )));
                }
                look_count - minimum
            };
            LibrarySelection::TopToHandAndTop {
                look: look_count,
                take_hand: minimum,
                take_top,
                rest: LibraryRestDestination::Bottom,
            }
        }
        _ => {
            let rest = match raw_remainder_dest {
                "library_bottom" => LibraryRestDestination::Bottom,
                "graveyard" if ctx.schema_version >= 6 => LibraryRestDestination::Graveyard,
                other => {
                    if ctx.schema_version >= 6 {
                        let _ = crate::lowering::instructions::library_hand::selection_lib_impulsive::parse_fixed_library_selection(
                            map,
                            ctx.schema_version,
                        )?;
                    }
                    return Err(err(format!(
                        "fixed_library_selection unsupported remainder_destination `{other}`"
                    )));
                }
            };
            if random_remainder && rest != LibraryRestDestination::Bottom {
                return Err(err(
                    "fixed_library_selection random_remainder is only supported for remainder_destination `library_bottom`",
                ));
            }

            match policy {
                "fixed_any" => {
                    if minimum == 0 {
                        return Err(err(
                            "fixed_library_selection fixed_any minimum must be positive u16",
                        ));
                    }
                    if minimum != maximum
                        || map["predicate_groups"].as_array().map(Vec::len) != Some(0)
                        || public_reveal
                        || selected_reveal
                    {
                        return Err(err(
                            "fixed_library_selection lacks exact private top-to-hand policy",
                        ));
                    }
                    if random_remainder {
                        if ctx.schema_version < 6 {
                            return Err(err(
                                "fixed_library_selection random remainder requires schema version 6+",
                            ));
                        }
                        // Unfiltered TopFilteredToHandAndRest preserves random bottom shuffling.
                        LibrarySelection::TopFilteredToHandAndRest {
                            look_count,
                            minimum,
                            maximum,
                            predicate: ObjectPredicate {
                                zones: vec![Zone::Library],
                                ..ObjectPredicate::default()
                            },
                            rest,
                            random_remainder: true,
                            selected_reveal: false,
                            public_reveal: false,
                        }
                    } else if rest == LibraryRestDestination::Bottom
                        && minimum == 1
                        && ((ctx.schema_version >= 6 && matches!(look_count, 2 | 3))
                            || look_count == 2)
                    {
                        LibrarySelection::TopToHand { look: look_count }
                    } else if ctx.schema_version >= 6 {
                        LibrarySelection::TopToHandAndRest {
                            look: look_count,
                            take: minimum,
                            rest,
                        }
                    } else {
                        return Err(err(
                            "fixed_library_selection TopToHandAndRest requires schema version 6+",
                        ));
                    }
                }
                "up_to_matching" => {
                    if ctx.schema_version < 6 {
                        return Err(err(
                            "fixed_library_selection TopFilteredToHandAndRest requires schema version 6+",
                        ));
                    }
                    let predicate = lower_filtered_predicate_groups(
                        &map["predicate_groups"],
                        ctx.schema_version,
                    )?;
                    LibrarySelection::TopFilteredToHandAndRest {
                        look_count,
                        minimum,
                        maximum,
                        predicate,
                        rest,
                        random_remainder,
                        selected_reveal,
                        public_reveal,
                    }
                }
                "all_matching" => {
                    if ctx.schema_version < 6 {
                        return Err(err(
                            "fixed_library_selection TopAllMatchingToHandAndRest requires schema version 6+",
                        ));
                    }
                    if minimum != 0 || maximum != look_count || random_remainder || selected_reveal
                    {
                        return Err(err(
                            "fixed_library_selection `all_matching` shape is outside the closed TopAllMatchingToHandAndRest contract",
                        ));
                    }
                    let predicate = lower_filtered_predicate_groups(
                        &map["predicate_groups"],
                        ctx.schema_version,
                    )?;
                    LibrarySelection::TopAllMatchingToHandAndRest {
                        look_count,
                        predicate,
                        rest,
                        public_reveal,
                    }
                }
                "optional_slots" => {
                    if ctx.schema_version < 6 {
                        return Err(err(
                            "fixed_library_selection TopOptionalSlotsToHandAndRest requires schema version 6+",
                        ));
                    }
                    if minimum != 0 {
                        return Err(err(
                            "fixed_library_selection `optional_slots` minimum must be 0",
                        ));
                    }
                    let slot_predicates = lower_optional_slot_predicates(
                        &map["predicate_groups"],
                        ctx.schema_version,
                    )?;
                    if slot_predicates.len() != usize::from(maximum) {
                        return Err(err(format!(
                            "fixed_library_selection `optional_slots` slot_predicates length ({}) must equal maximum ({maximum})",
                            slot_predicates.len()
                        )));
                    }
                    LibrarySelection::TopOptionalSlotsToHandAndRest {
                        look_count,
                        slot_predicates,
                        rest,
                        random_remainder,
                        public_reveal,
                        selected_reveal,
                    }
                }
                other => {
                    if ctx.schema_version >= 6 {
                        let _ = crate::lowering::instructions::library_hand::selection_lib_impulsive::parse_fixed_library_selection(
                            map,
                            ctx.schema_version,
                        )?;
                    }
                    return Err(err(format!(
                        "fixed_library_selection unsupported selection_policy `{other}`"
                    )));
                }
            }
        }
    };

    let op = Operation::Library {
        instruction: LibraryInstruction::Selection { selection },
    };
    op.validate()
        .map_err(|e| err(format!("invalid LibrarySelection: {e}")))?;
    Ok(op)
}

/// Lower `fixed_impulse_access` to [`LibraryInstruction::ExileTopAndPermit`].
///
/// Widens admitted event/zone triggers and allows any positive `u16` `count`
/// for `until_end_of_turn`, `until_end_of_next_turn`, and `until_next_end_step`
/// (*Act on Impulse*, *Inspired Tinkering*, *Escape to the Wilds*, *Chandra,
/// Fire Artisan*, *Questing Druid*, *Yasmin Khan*, *Haste Magic*,
/// *Now THIS Is Aether Racing*), plus the existing v21 graveyard-free spell
/// shape. In schema v6, controller-scoped impulse access does not require
/// `targets.is_empty()` so targeted multi-clause spells like *Blazing
/// Crescendo* and *Mjölnir's Might* lower cleanly. Schema v5 retains the
/// untargeted resolving-spell contract.
pub(crate) fn lower_fixed_impulse_access(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 5 {
        return Err(err(
            "fixed_impulse_access requires an untargeted V5+ ability",
        ));
    }
    if ctx.schema_version >= 6 {
        require_library_event_zone(ctx, "fixed_impulse_access")?;
    } else if !targets.is_empty() || !is_spell_source(ctx) {
        return Err(err(
            "fixed_impulse_access requires an untargeted V5+ resolving spell",
        ));
    }
    if str_field(map, "player") != Some("$controller") {
        return Err(err(
            "fixed_impulse_access requires controller player (targeted exile-top is unrepresented on LibraryInstruction::ExileTopAndPermit)",
        ));
    }
    let count = parse_count_or_dynamic_gap(
        map,
        "fixed_impulse_access",
        "LibraryInstruction::ExileTopAndPermit",
    )?;
    let duration = match str_field(map, "duration") {
        Some("until_end_of_next_turn") => ImpulseDuration::UntilEndOfNextTurn,
        Some("until_end_of_turn") if ctx.schema_version >= 6 => ImpulseDuration::ThisTurn,
        Some("until_next_end_step") if ctx.schema_version >= 6 => ImpulseDuration::UntilNextEndStep,
        Some("until_next_end_step") => {
            return Err(err(
                "fixed_impulse_access duration `until_next_end_step` requires schema version 6+",
            ));
        }
        _ => {
            return Err(err(
                "fixed_impulse_access requires `until_end_of_turn`, `until_end_of_next_turn`, or `until_next_end_step`",
            ));
        }
    };
    if let Some(version) = map.get("schema_version").and_then(as_u16) {
        let hidden_clause = match version {
            9 => Some("free cast (`without paying its mana cost`, e.g. Urza, Lord High Artificer)"),
            10 => Some(
                "type-restricted free cast (`instant and sorcery spells ... without paying their mana costs`, Ral, Leyline Prodigy)",
            ),
            13 => Some("end-step cleanup and Eldrazi Spawn tokens (Glimpse the Impossible)"),
            15 => Some("conditional Dinosaur/Treasure token creation (Bonehoard Dracosaur)"),
            18 => Some("free cast (`without paying its mana cost`) and Storm (Mind's Desire)"),
            22 => Some("+X/+0 buff equal to exiled card's mana value (Tavern Brawler)"),
            23 => Some(
                "type-restricted cast permission (`If it's a Goblin creature card`, Rundvelt Hordemaster)",
            ),
            _ => None,
        };
        if let Some(reason) = hidden_clause {
            return Err(err(format!(
                "fixed_impulse_access schema_version {version} has hidden clause unrepresented on LibraryInstruction::ExileTopAndPermit: {reason}"
            )));
        }
    }
    if exact_keys(map, &["op", "player", "count", "duration"]) {
        if ctx.schema_version >= 6 {
            let op = Operation::Library {
                instruction: LibraryInstruction::ExileTopAndPermit {
                    count,
                    graveyard_free: false,
                    duration,
                },
            };
            op.validate()
                .map_err(|e| err(format!("invalid ExileTopAndPermit instruction: {e}")))?;
            return Ok(op);
        }
        if count == 2 && duration == ImpulseDuration::UntilEndOfNextTurn {
            return Ok(Operation::Library {
                instruction: LibraryInstruction::ExileTopAndPermit {
                    count: 2,
                    graveyard_free: false,
                    duration,
                },
            });
        }
    }
    if is_spell_source(ctx)
        && exact_keys(
            map,
            &["op", "player", "count", "duration", "schema_version"],
        )
        && count == 3
        && duration == ImpulseDuration::UntilEndOfNextTurn
        && as_u16(&map["schema_version"]) == Some(21)
        && ctx.has_capability("zone.impulse_access.graveyard_optional_price")
    {
        return Ok(Operation::Library {
            instruction: LibraryInstruction::ExileTopAndPermit {
                count: 3,
                graveyard_free: true,
                duration,
            },
        });
    }
    Err(err(
        "fixed_impulse_access has an unsupported count or version",
    ))
}

/// Lower `exile_top` / `exile_top_library_card`.
///
/// In schema v6+, `ExileTopLibraryCardSpec::Plain` lowers directly to
/// [`LibraryInstruction::ExileTop`] (face-up, no play permission). Linked and
/// play-until-next-exile variants remain fail-closed until their dedicated
/// exile-permission bindings are represented.
pub(crate) fn lower_exile_top(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    let op = str_field(map, "op").unwrap_or("exile_top");
    if ctx.schema_version >= 6
        && op == crate::lowering::cast_permissions::impulse::OP_EXILE_TOP_LIBRARY_CARD
    {
        let spec = crate::lowering::cast_permissions::impulse::parse_exile_top_library_card(
            map,
            ctx.schema_version,
        )?;
        let shape = match spec {
            crate::lowering::cast_permissions::impulse::ExileTopLibraryCardSpec::Plain {
                player,
            } => {
                let mill_player = match player.as_str() {
                    "$controller" => MillPlayer::Controller,
                    "$context.target" | "$context.player" => MillPlayer::EventRecipient,
                    "$target.0" => {
                        if !matches!(
                            targets.first(),
                            Some(TargetRequirement::Player | TargetRequirement::OpponentPlayer)
                        ) {
                            return Err(err(
                                "exile_top_library_card player `$target.0` requires a declared player target at slot 0",
                            ));
                        }
                        MillPlayer::Target { slot: 0 }
                    }
                    other => {
                        return Err(err(format!(
                            "exile_top_library_card has unsupported player binding `{other}`"
                        )));
                    }
                };
                let instruction = LibraryInstruction::ExileTop {
                    count: 1,
                    player: mill_player,
                    face_down: false,
                };
                instruction
                    .clone()
                    .validate()
                    .map_err(|e| err(format!("invalid ExileTop instruction: {e}")))?;
                return Ok(Operation::Library { instruction });
            }
            crate::lowering::cast_permissions::impulse::ExileTopLibraryCardSpec::LinkedExilePlay { .. } => {
                "linked_exile_play"
            }
            crate::lowering::cast_permissions::impulse::ExileTopLibraryCardSpec::PlayUntilNextExile { .. } => {
                "play_until_next_exile"
            }
            crate::lowering::cast_permissions::impulse::ExileTopLibraryCardSpec::LinkedColorCastExile { .. } => {
                "linked_color_cast_exile"
            }
            crate::lowering::cast_permissions::impulse::ExileTopLibraryCardSpec::SharedTurnExile { .. } => {
                "shared_turn_exile"
            }
            crate::lowering::cast_permissions::impulse::ExileTopLibraryCardSpec::LinkedLandfallPlay { .. } => {
                "linked_landfall_play"
            }
        };
        return Err(err(format!(
            "opcode `{op}` (`{shape}`) is unrepresented: no linked LibraryInstruction::ExileTop variant with cast permission"
        )));
    }
    Err(err(format!(
        "opcode `{op}` is unrepresented: requires schema version 6+ and LibraryInstruction::ExileTop"
    )))
}

pub(crate) fn lower_upkeep_impulse_with_source_power(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
) -> LoweringResult<Operation> {
    let ability = ctx.current_ability.ok_or_else(|| err("source-power impulse lacks its granted upkeep"))?;
    let condition = serde_json::json!({"all":[
        {"field":"player","op":"eq","value":"$source.controller"},
        {"field":"step","op":"eq","value":"upkeep"}
    ]});
    let envelope = serde_json::json!({
        "op":"fixed_impulse_access","player":"$controller","duration":"until_end_of_turn",
        "count":1,"schema_version":22
    });
    if ctx.schema_version < 6 || !targets.is_empty() || ctx.current_instruction_index != Some(0)
        || ctx.has_instruction_children() || ctx.current_mode.is_some()
        || ability.event != "step.begin" || ability.active_zone != "battlefield"
        || !ability.has_coverage("granted_triggered_ability")
        || ability.event_condition.as_ref() != Some(&condition)
        || ability.target_schema.as_ref().is_some_and(|target| !target.is_null())
        || envelope.as_object() != Some(map)
        || !matches!(ability.effects.as_slice(), [only] if *only == envelope)
        || ![
            "continuous.resolution.fixed_characteristics_until_end_of_turn",
            "trigger.effect.fixed_event", "trigger.placement.apnap", "zone.impulse_access.fixed"
        ].iter().all(|cap| ability.has_capability(cap))
    {
        return Err(err("source-power impulse requires its exact granted controller-upkeep body"));
    }
    Ok(Operation::Library { instruction: LibraryInstruction::ExileTopGrantPlayAndModifySourcePower })
}

pub(crate) fn lower_upkeep_reveal_mana_value(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    let ability = ctx.current_ability.ok_or_else(|| err("cohort reveal lacks its upkeep source"))?;
    let condition = serde_json::json!({"all":[
        {"field":"player","op":"eq","value":"$source.controller"},
        {"field":"step","op":"eq","value":"upkeep"}
    ]});
    let envelope = serde_json::json!({
        "op":"each_player_reveal_mv_loss", "each_player_reveal_mv_loss_version":1,
        "each_player_reveal_mv_loss":{
            "controller":"$controller","destination":"hand","order":"apnap","public_reveal":true
        }
    });
    if ctx.schema_version < 6 || !targets.is_empty()
        || ctx.current_instruction_index != Some(0) || ctx.has_instruction_children()
        || ctx.current_mode.is_some() || ability.event != "step.begin" || ability.active_zone != "battlefield"
        || ability.target_schema.as_ref().is_some_and(|schema| !schema.is_null())
        || ability.event_condition.as_ref() != Some(&condition)
        || !matches!(ability.effects.as_slice(), [only] if *only == envelope)
        || envelope.as_object() != Some(map)
        || ![
            "life.change.effect", "trigger.effect.fixed_event", "trigger.placement.apnap",
            "trigger.upkeep.each_player_reveal_top_mv_life_loss_to_hand", "zone.change.destination_replacement",
        ].iter().all(|cap| ability.has_capability(cap))
    {
        return Err(err("cohort reveal requires the exact controller upkeep and mana-value life loss"));
    }
    Ok(Operation::Library { instruction: LibraryInstruction::EachPlayerRevealTopLoseManaValueToHand })
}

/// Lower `exile_each_opponent_library_top`.
///
/// In schema v6+, `schema_version == 1` with exact keys
/// `["controller", "op", "schema_version"]` and `controller == "$controller"`
/// lowers directly to [`LibraryInstruction::ExileTop`] with
/// `count: 1`, `player: MillPlayer::Opponents`, `face_down: false`.
pub(crate) fn lower_exile_each_opponent_library_top(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    _targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 6 {
        return Err(err(
            "opcode `exile_each_opponent_library_top` is unrepresented: requires schema version 6+ and LibraryInstruction::ExileTop",
        ));
    }
    let schema_version = map
        .get("schema_version")
        .and_then(Value::as_u64)
        .ok_or_else(|| {
            err("exile_each_opponent_library_top requires an integer `schema_version` field")
        })?;
    if schema_version == 4 && _targets.is_empty() && ctx.current_instruction_index == Some(0)
        && ctx.instruction_child_depth == 0 && ctx.current_ability.is_some_and(|ability| {
            crate::lowering::triggers::combat::player_attacked::attacking_opponent_exile(ctx.schema_version, ability)
                && ability.effects[0].as_object() == Some(map)
        })
    {
        return Ok(Operation::Library { instruction: LibraryInstruction::PlayAttackerTopWhileExiled });
    }
    if schema_version == 2 {
        let exact = serde_json::json!({
            "op":"exile_each_opponent_library_top","controller":"$controller","schema_version":2,
        });
        let condition = serde_json::json!({"all":[
            {"field":"player","op":"eq","value":"$source.controller"},
            {"field":"step","op":"eq","value":"end_step"},
        ]});
        let oracle = "At the beginning of your end step, exile the top card of each opponent's library. You may play those cards for as long as they remain exiled. If you cast a spell this way, you may spend mana as though it were mana of any color to cast it.";
        if _targets.is_empty() && ctx.current_instruction_index == Some(0)
            && ctx.instruction_child_depth == 0 && exact.as_object() == Some(map)
            && ctx.current_ability.is_some_and(|ability| {
                ability.event == "step.begin" && ability.active_zone == "battlefield"
                    && ability.event_condition.as_ref() == Some(&condition)
                    && ability.trigger_limit.is_none() && ability.effects == [exact]
                    && ["permission.exile.opponent_library_incarnation", "mana.spending.as_though"]
                        .iter().all(|capability| ability.has_capability(capability))
                    && ability.source_line().and_then(|line| line.checked_sub(1))
                        .and_then(|index| ctx.face.and_then(|face| face.oracle_text.lines().nth(index as usize)))
                        == Some(oracle)
            })
        {
            return Ok(Operation::Library { instruction: LibraryInstruction::PlayOpponentsTopWhileExiled });
        }
        return Err(err("each opponent top-card permission differs from its closed end-step source"));
    }
    if schema_version != 1 {
        return Err(err(format!(
            "opcode `exile_each_opponent_library_top` schema_version {schema_version} is unrepresented: no opponent-library exile play-permission/filter variant"
        )));
    }
    require_exact_keys(
        map,
        &["controller", "op", "schema_version"],
        "exile_each_opponent_library_top",
    )?;
    let controller = str_field(map, "controller").ok_or_else(|| {
        err("exile_each_opponent_library_top requires string `controller` field")
    })?;
    if controller != "$controller" {
        return Err(err(format!(
            "exile_each_opponent_library_top has unsupported controller binding `{controller}`"
        )));
    }
    let instruction = LibraryInstruction::ExileTop {
        count: 1,
        player: MillPlayer::Opponents,
        face_down: false,
    };
    instruction
        .clone()
        .validate()
        .map_err(|e| err(format!("invalid ExileTop instruction: {e}")))?;
    Ok(Operation::Library { instruction })
}

/// Privately inspect the controller's prefix, optionally retain one on top,
/// and move the rest to the graveyard through the ordinary library selection.
pub(crate) fn lower_keep_one_mill_rest(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    const OP: &str = "etb_look_top_keep_one_mill_rest";
    const VERSION: &str = "etb_look_top_keep_one_mill_rest_version";
    require_exact_keys(map, &["op", OP, VERSION], OP)?;
    require_library_event_zone(ctx, OP)?;
    let ability = ctx.current_ability.ok_or_else(|| err("missing entry ability"))?;
    if ctx.schema_version < 6
        || map.get(VERSION).and_then(Value::as_u64) != Some(1)
        || ability.event != "permanent.enter.self"
        || ability.active_zone != "battlefield"
        || !targets.is_empty()
        || ability.target_schema.is_some()
        || !ability.has_capability("library.select.fixed_controller")
        || !ability.has_capability("zone.change.destination_replacement")
    {
        return Err(err("top keep-or-mill requires its controller's untargeted entry ability"));
    }
    let body = map.get(OP).and_then(Value::as_object)
        .ok_or_else(|| err("top keep-or-mill requires a selection descriptor"))?;
    require_exact_keys(body, &[
        "controller", "keep_count", "look_count", "public_reveal",
        "remainder_destination", "selected_destination",
    ], OP)?;
    if str_field(body, "controller") != Some("$controller")
        || body.get("keep_count").and_then(Value::as_u64) != Some(1)
        || body.get("public_reveal").and_then(Value::as_bool) != Some(false)
        || str_field(body, "remainder_destination") != Some("graveyard")
        || str_field(body, "selected_destination") != Some("library_top")
    {
        return Err(err("unsupported top keep-or-mill player, disclosure or destination"));
    }
    let look = body.get("look_count").and_then(as_positive_u16)
        .ok_or_else(|| err("top keep-or-mill requires a positive fixed look count"))?;
    Ok(Operation::Library {
        instruction: LibraryInstruction::VariableSelection {
            look_count: AmountExpr::Fixed(i32::from(look)),
            minimum: 0,
            maximum: LibrarySelectionMax::Fixed(1),
            predicate_groups: Vec::new(),
            selection_policy: VariableSelectionPolicy::UpToAny,
            selected_destination: VariableSelectedDestination::LibraryTop,
            entry_tapped: false,
            public_reveal: false,
            selected_reveal: false,
            remainder_destination: LibraryRestDestination::Graveyard,
            remainder_order: RemainderOrder::Chosen,
        },
    })
}

/// Validate and lower `reveal_until` / `reveal_until_library_selection`.
///
/// In schema v6+, `Standard` `reveal_until_library_selection` shapes with
/// `schema_version: 1`, a positive fixed `stop_count`, `Library`-scoped
/// predicate groups, `selected_destination` in `{hand, battlefield}`, and
/// `remainder_destination` in `{library_bottom, graveyard}` lower directly to
/// [`LibraryInstruction::RevealUntil`]. Version 3 is reserved for the player-capped
/// announced-X land reveal. Other extended variants (
/// such as reflexive-trigger *Yuna's Whistle*, `exile_count`,
/// `bare`, and `grouped_assimilation`) fail closed.
pub(crate) fn lower_reveal_until(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    _targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    let op = str_field(map, "op").unwrap_or("reveal_until");
    if ctx.schema_version < 6 {
        return Err(err(format!(
            "opcode `{op}` requires schema version 6+"
        )));
    }
    if op == crate::lowering::instructions::library_hand::selection_lib_impulsive::OP_REVEAL_UNTIL_LIBRARY_SELECTION {
        use crate::lowering::instructions::library_hand::selection_lib_impulsive::{
            RemainderDestination as SpecRemainderDest, RemainderOrder as SpecRemainderOrder,
            RevealUntilLibrarySelectionSpec, RevealUntilSelection as SpecSelection,
            SelectedDestination as SpecSelectedDest, StopCountSpec,
            parse_reveal_until_library_selection,
        };
        let spec = parse_reveal_until_library_selection(map, ctx.schema_version)?;
        let detail = match spec {
            RevealUntilLibrarySelectionSpec::Standard {
                schema_version,
                predicate_groups: raw_groups,
                selection,
                stop_count,
                selected_destination,
                entry_tapped,
                remainder_destination,
                remainder_order,
                ..
            } => {
                if !matches!((schema_version, &stop_count),
                    (1, StopCountSpec::Fixed(_)) | (3, StopCountSpec::X))
                {
                    return Err(err(format!(
                        "opcode `{op}` (`schema_version={schema_version}`) is unrepresented on LibraryInstruction::RevealUntil"
                    )));
                }
                let class_level = ctx.current_ability.is_some_and(|ability|
                    ability.event == crate::lowering::layouts_extra::EVENT_CLASS_LEVEL_CHANGED_SELF);
                if !class_level {
                    require_library_event_zone(ctx, op)?;
                }
                if entry_tapped && selected_destination == SpecSelectedDest::Hand {
                    return Err(err(
                        "reveal_until_library_selection cannot set entry_tapped=true when selected_destination is `hand`",
                    ));
                }
                let (stop_count, stop_count_expr) = match stop_count {
                    StopCountSpec::Fixed(n) => (n, None),
                    StopCountSpec::X => {
                        use _np_rules_native::game::artifacts::cost::AnnouncedXLimit;
                        let ability = ctx.current_ability.ok_or_else(|| err("missing X spell frame"))?;
                        if !is_spell_source(ctx)
                            || !_targets.is_empty()
                            || ability.target_schema.is_some()
                            || !matches!(ability.effects.as_slice(), [body] if body.as_object() == Some(map))
                            || !crate::lowering::costs::lower_spell_cost(ctx, ability)?.is_some_and(|cost| {
                                cost.x_units == 1 && cost.x_limit == Some(AnnouncedXLimit::PlayersInGame)
                            })
                        {
                            return Err(err("announced land reveal requires its player-capped spell price"));
                        }
                        (1, Some(AmountExpr::Captured(BoundAmountRef::AnnouncedX)))
                    }
                };
                let selection = match selection {
                    SpecSelection::Matching => RevealUntilSelection::Matching,
                    SpecSelection::AllRevealed => RevealUntilSelection::AllRevealed,
                };
                let selected_destination = match selected_destination {
                    SpecSelectedDest::Hand => RevealUntilSelectedDestination::Hand,
                    SpecSelectedDest::Battlefield => RevealUntilSelectedDestination::Battlefield,
                    other => {
                        return Err(err(format!(
                            "reveal_until_library_selection unsupported selected_destination {other:?}"
                        )));
                    }
                };
                let remainder_destination = match remainder_destination {
                    SpecRemainderDest::LibraryBottom => LibraryRestDestination::Bottom,
                    SpecRemainderDest::Graveyard => LibraryRestDestination::Graveyard,
                    other => {
                        return Err(err(format!(
                            "reveal_until_library_selection unsupported remainder_destination {other:?}"
                        )));
                    }
                };
                let remainder_order = match remainder_order {
                    SpecRemainderOrder::Random => RemainderOrder::Random,
                    SpecRemainderOrder::Chosen => RemainderOrder::Chosen,
                };
                let mut predicate_groups = Vec::with_capacity(raw_groups.len());
                for group in &raw_groups {
                    if group.is_empty() {
                        return Err(err(
                            "reveal_until_library_selection predicate group must be non-empty",
                        ));
                    }
                    let mut lowered_group = Vec::with_capacity(group.len());
                    for raw_pred in group {
                        let pred = lower_object_predicate_ext(
                            raw_pred,
                            Some(&[Zone::Library]),
                            None,
                            None,
                            ctx.schema_version,
                            true,
                            true,
                            false,
                        )?;
                        pred.validate()
                            .map_err(|e| err(format!("invalid reveal-until predicate: {e}")))?;
                        lowered_group.push(pred);
                    }
                    predicate_groups.push(lowered_group);
                }
                if class_level {
                    use _np_rules_native::game::artifacts::CardType;
                    let artifacts = ObjectPredicate {
                        zones: vec![Zone::Library], types_any: vec![CardType::Artifact],
                        ..ObjectPredicate::default()
                    };
                    let valid_trigger = ctx.current_ability.is_some_and(|ability|
                        ability.active_zone == "battlefield" && ability.target_schema.is_none()
                        && ability.trigger_limit.is_none() && ability.handlers.is_empty()
                        && matches!(ability.effects.as_slice(), [effect] if effect.as_object() == Some(map))
                        && ability.event_condition.as_ref() == Some(&serde_json::json!({
                            "field":"level","op":"eq","value":2
                        }))
                        && ["library.select.fixed_controller", "library.select.reveal_until_controller",
                            "permanent.class.fixed_lifecycle", "trigger.effect.fixed_event", "trigger.placement.apnap"]
                            .into_iter().all(|cap| ability.has_capability(cap)));
                    if !valid_trigger || !_targets.is_empty() || ctx.has_instruction_children()
                        || ctx.current_mode.is_some() || schema_version != 1 || stop_count != 1
                        || selection != RevealUntilSelection::Matching
                        || selected_destination != RevealUntilSelectedDestination::Hand || entry_tapped
                        || remainder_destination != LibraryRestDestination::Bottom
                        || remainder_order != RemainderOrder::Random || predicate_groups != vec![vec![artifacts]]
                    {
                        return Err(err("class reveal needs the exact level-two artifact-to-hand trigger"));
                    }
                }
                if schema_version == 3 {
                    let lands = ObjectPredicate {
                        zones: vec![Zone::Library],
                        types_any: vec![_np_rules_native::game::artifacts::CardType::Land],
                        ..ObjectPredicate::default()
                    };
                    if selection != RevealUntilSelection::Matching
                        || selected_destination != RevealUntilSelectedDestination::Battlefield
                        || !entry_tapped
                        || remainder_destination != LibraryRestDestination::Bottom
                        || remainder_order != RemainderOrder::Random
                        || predicate_groups != vec![vec![lands]]
                    {
                        return Err(err("unsupported player-capped land reveal result"));
                    }
                }
                let op = Operation::Library {
                    instruction: LibraryInstruction::RevealUntil {
                        predicate_groups,
                        selection,
                        stop_count,
                        stop_count_expr,
                        selected_destination,
                        entry_tapped,
                        remainder_destination,
                        remainder_order,
                    },
                };
                op.validate()
                    .map_err(|e| err(format!("invalid LibraryInstruction::RevealUntil: {e}")))?;
                return Ok(op);
            }
            RevealUntilLibrarySelectionSpec::ExileCount { exile_count, .. } => {
                format!("`exile_count` (exile_count={exile_count})")
            }
            RevealUntilLibrarySelectionSpec::Bare { .. } => "`bare`".to_owned(),
            RevealUntilLibrarySelectionSpec::GroupedAssimilation {
                grouped_assimilation,
                ..
            } => format!("`grouped_assimilation` (grouped_assimilation={grouped_assimilation})"),
        };
        return Err(err(format!(
            "opcode `{op}` ({detail}) is unrepresented on LibraryInstruction::RevealUntil"
        )));
    }
    Err(err(format!(
        "opcode `{op}` is unrepresented on LibraryInstruction::RevealUntil"
    )))
}

/// Lower `variable_library_selection` to [`LibraryInstruction::VariableSelection`].
///
/// Closed shapes with `AmountExpr`-representable `look_count`, supported
/// `selection_policy`, `selected_destination`, and `remainder_destination`
/// lower directly. Extended variants (`stage`, `kicked`, non-null
/// `mana_value_limit`, `random_matching`, hideaway/exile destinations, or
/// alternate remainder destinations) fail closed until represented.
pub(crate) fn lower_variable_library_selection(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    _targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    use crate::lowering::instructions::library_hand::selection_lib_impulsive::{
        RemainderDestination as SpecRemainderDest, RemainderOrder as SpecRemainderOrder,
        SelectedDestination as SpecSelectedDest, SelectionMaxSpec,
        SelectionPolicy as SpecPolicy, parse_variable_library_selection,
    };
    let spec = parse_variable_library_selection(map, ctx.schema_version)?;
    require_library_event_zone(ctx, "variable_library_selection")?;

    if spec
        .mana_value_limit
        .as_ref()
        .is_some_and(|value| !value.is_null())
    {
        return Err(err(
            "opcode `variable_library_selection` (`mana_value_limit`) is unrepresented on LibraryInstruction::VariableSelection",
        ));
    }

    let selection_policy = match spec.selection_policy {
        SpecPolicy::FixedAny => VariableSelectionPolicy::FixedAny,
        SpecPolicy::UpToAny => VariableSelectionPolicy::UpToAny,
        SpecPolicy::UpToMatching => VariableSelectionPolicy::UpToMatching,
        SpecPolicy::AllMatching => VariableSelectionPolicy::AllMatching,
        SpecPolicy::OptionalSlots => VariableSelectionPolicy::OptionalSlots,
        SpecPolicy::RandomMatching => {
            return Err(err(
                "opcode `variable_library_selection` (`random_matching`) is unrepresented on LibraryInstruction::VariableSelection",
            ));
        }
    };

    let selected_destination = match spec.selected_destination {
        None | Some(SpecSelectedDest::Hand) => VariableSelectedDestination::Hand,
        Some(SpecSelectedDest::LibraryTop) => VariableSelectedDestination::LibraryTop,
        Some(SpecSelectedDest::Battlefield) => VariableSelectedDestination::Battlefield,
        Some(other) => {
            return Err(err(format!(
                "opcode `variable_library_selection` unsupported selected_destination {other:?}"
            )));
        }
    };

    let entry_tapped = spec.entry_tapped.unwrap_or(false);
    if entry_tapped && selected_destination != VariableSelectedDestination::Battlefield {
        return Err(err(
            "opcode `variable_library_selection` cannot set entry_tapped=true when selected_destination is not `battlefield`",
        ));
    }

    let remainder_destination = match spec.remainder_destination {
        SpecRemainderDest::LibraryBottom => LibraryRestDestination::Bottom,
        SpecRemainderDest::Graveyard => LibraryRestDestination::Graveyard,
        other => {
            return Err(err(format!(
                "opcode `variable_library_selection` unsupported remainder_destination {other:?}"
            )));
        }
    };

    let remainder_order = match spec.remainder_order {
        SpecRemainderOrder::Chosen => RemainderOrder::Chosen,
        SpecRemainderOrder::Random => RemainderOrder::Random,
    };

    if remainder_order == RemainderOrder::Random
        && remainder_destination != LibraryRestDestination::Bottom
    {
        return Err(err(
            "opcode `variable_library_selection` random remainder_order is only supported for remainder_destination `library_bottom`",
        ));
    }

    let maximum = match spec.maximum {
        SelectionMaxSpec::Fixed(n) => LibrarySelectionMax::Fixed(n),
        SelectionMaxSpec::AllLooked => LibrarySelectionMax::AllLooked,
    };

    let look_count = if spec.look_count.kind == "actual_cast_mana_total" {
        let ability = ctx.current_ability.ok_or_else(|| err("missing resolving spell"))?;
        if ctx.schema_version < 6
            || spec.schema_version != 4
            || spec.look_count.schema_version != 1
            || !is_spell_source(ctx)
            || !_targets.is_empty()
            || ability.target_schema.is_some()
            || !matches!(ability.effects.as_slice(), [body] if body.as_object() == Some(map))
            || !ability.has_capability("casting.payment.mana_unit_counts")
            || !ability.has_capability("library.select.variable_controller")
            || spec.kicked.is_some()
            || spec.stage.is_some()
        {
            return Err(err("actual cast mana window requires its untargeted resolving spell"));
        }
        AmountExpr::Captured(BoundAmountRef::CastManaSpentTotal)
    } else {
        crate::lowering::quantities::lower_amount(&spec.look_count.payload, ctx.schema_version)
            .map_err(|e| {
                err(format!(
                    "opcode `variable_library_selection` unsupported look_count `{}`: {e}",
                    spec.look_count.kind
                ))
            })?
    };

    let mut predicate_groups = Vec::with_capacity(spec.predicate_groups.len());
    for group in &spec.predicate_groups {
        if group.is_empty() {
            return Err(err(
                "variable_library_selection predicate group must be non-empty",
            ));
        }
        let mut lowered_group = Vec::with_capacity(group.len());
        for raw_pred in group {
            let pred = lower_object_predicate_ext(
                raw_pred,
                Some(&[Zone::Library]),
                None,
                None,
                ctx.schema_version,
                true,
                true,
                false,
            )?;
            pred.validate()
                .map_err(|e| err(format!("invalid variable library predicate: {e}")))?;
            lowered_group.push(pred);
        }
        predicate_groups.push(lowered_group);
    }

    let base_op = Operation::Library {
        instruction: LibraryInstruction::VariableSelection {
            look_count: look_count.clone(),
            minimum: spec.minimum,
            maximum,
            predicate_groups: predicate_groups.clone(),
            selection_policy,
            selected_destination,
            entry_tapped,
            public_reveal: spec.public_reveal,
            selected_reveal: spec.selected_reveal,
            remainder_destination,
            remainder_order,
        },
    };
    base_op
        .validate()
        .map_err(|e| err(format!("invalid LibraryInstruction::VariableSelection: {e}")))?;

    if let Some(stage) = spec.stage.as_deref() {
        // Thassa's Oracle: stage="inspect" devotion top-1 selection followed by devotion >= library size win check.
        let devotion_color = match &look_count {
            AmountExpr::PublicQuery {
                quantity:
                    QueryQuantity {
                        domain: QueryDomain::ControllerDevotion(color),
                        ..
                    },
                read: ObjectRead::Current,
            } => Some(*color),
            _ => None,
        };
        if stage == "inspect"
            && spec.schema_version == 5
            && selection_policy == VariableSelectionPolicy::UpToAny
            && spec.minimum == 0
            && matches!(maximum, LibrarySelectionMax::Fixed(1))
            && selected_destination == VariableSelectedDestination::LibraryTop
            && remainder_destination == LibraryRestDestination::Bottom
            && remainder_order == RemainderOrder::Random
            && predicate_groups.is_empty()
            && !spec.public_reveal
            && !spec.selected_reveal
            && spec.kicked.is_none()
            && let Some(color) = devotion_color
        {
            let win_check = Operation::Conditional {
                condition: EffectCondition::PublicCondition(
                    PublicCondition::ControllerDevotionAtLeastLibrarySize { color },
                ),
                then_body: vec![Operation::WinGame {
                    recipient: RecipientRef::Controller,
                }],
                else_body: Vec::new(),
            };
            let seq = Operation::Sequence {
                body: vec![base_op, win_check],
            };
            seq.validate()
                .map_err(|e| err(format!("invalid devotion library win sequence: {e}")))?;
            return Ok(seq);
        }
        return Err(err(
            "opcode `variable_library_selection` (`stage`) is unrepresented on LibraryInstruction::VariableSelection",
        ));
    }

    if let Some(kicked) = spec.kicked.as_deref() {
        // Consult the Star Charts: kicked puts 2 cards into hand instead of 1.
        if kicked == "$context.kicked"
            && selection_policy == VariableSelectionPolicy::FixedAny
            && spec.minimum == 1
            && matches!(maximum, LibrarySelectionMax::Fixed(1))
            && selected_destination == VariableSelectedDestination::Hand
            && predicate_groups.is_empty()
        {
            let kicked_op = Operation::Library {
                instruction: LibraryInstruction::VariableSelection {
                    look_count,
                    minimum: 2,
                    maximum: LibrarySelectionMax::Fixed(2),
                    predicate_groups,
                    selection_policy,
                    selected_destination,
                    entry_tapped,
                    public_reveal: spec.public_reveal,
                    selected_reveal: spec.selected_reveal,
                    remainder_destination,
                    remainder_order,
                },
            };
            kicked_op
                .validate()
                .map_err(|e| err(format!("invalid kicked VariableSelection: {e}")))?;
            let conditional = Operation::Conditional {
                condition: EffectCondition::PaidKicker,
                then_body: vec![kicked_op],
                else_body: vec![base_op],
            };
            conditional
                .validate()
                .map_err(|e| err(format!("invalid kicked VariableSelection conditional: {e}")))?;
            return Ok(conditional);
        }
        return Err(err(
            "opcode `variable_library_selection` (`kicked`) is unrepresented on LibraryInstruction::VariableSelection",
        ));
    }

    Ok(base_op)
}

/// Fail-closed schema-v6 validator for `discard_hands_then_draw`.
pub(crate) fn lower_discard_hands_then_draw(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    _targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    let spec = crate::lowering::instructions::library_hand::discard_lib_impulsive::parse_discard_hands_then_draw(map, ctx.schema_version)?;
    let variant = match spec {
        crate::lowering::instructions::library_hand::discard_lib_impulsive::DiscardHandsThenDrawSpec::Standard { .. } => "standard",
        crate::lowering::instructions::library_hand::discard_lib_impulsive::DiscardHandsThenDrawSpec::PromptedCount { .. } => "prompted_count",
    };
    Err(err(format!(
        "opcode `discard_hands_then_draw` (`{variant}`) is unrepresented: Operation::DiscardHands only discards without drawing"
    )))
}

/// Lower `exile_fixed_library_tops_and_cast` for supported V6 scopes.
///
/// `controller_chosen_impulse` (schema_version 2, fixed positive count,
/// `until_end_of_turn` or `until_end_of_next_turn`, no supplier/decline/source)
/// lowers to `Operation::ExileTopAndChooseForPlay`. All other scopes
/// (`opponent_chosen_impulse`, `each_library`, `cast_event_library`, etc.)
/// remain fail-closed until their foreign-owner/any-mana/resolving-cast
/// runtime carriers exist.
pub(crate) fn lower_exile_fixed_library_tops_and_cast(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    _targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    let spec =
        crate::lowering::cast_permissions::impulse::parse_exile_fixed_library_tops_and_cast(
            map,
            ctx.schema_version,
        )?;
    if spec.scope == "controller_chosen_impulse" {
        if spec.schema_version != Some(2)
            || spec.player != "$controller"
            || spec.supplier.is_some()
            || spec.decline.is_some()
            || spec.source.is_some()
            || spec.minimum_total.is_some()
            || spec.wand_of_wonder_d20_version.is_some()
        {
            return Err(err(
                "exile_fixed_library_tops_and_cast controller_chosen_impulse requires schema_version 2 controller-only fields",
            ));
        }
        let Some(crate::lowering::cast_permissions::impulse::ExileTopsCountSpec::Fixed(count)) =
            spec.count
        else {
            return Err(err(
                "exile_fixed_library_tops_and_cast controller_chosen_impulse requires fixed positive count",
            ));
        };
        let duration = match spec.duration.as_deref() {
            Some("until_end_of_turn") => ImpulseDuration::ThisTurn,
            Some("until_end_of_next_turn") => ImpulseDuration::UntilEndOfNextTurn,
            other => {
                return Err(err(format!(
                    "exile_fixed_library_tops_and_cast controller_chosen_impulse has unsupported duration {other:?}"
                )));
            }
        };
        let op = Operation::ExileTopAndChooseForPlay { count, duration };
        op.validate()
            .map_err(|e| err(format!("invalid Operation::ExileTopAndChooseForPlay: {e}")))?;
        return Ok(op);
    }
    Err(err(format!(
        "opcode `exile_fixed_library_tops_and_cast` (scope `{}`) is unrepresented: LibraryInstruction::ExileTopAndPermit permits all exiled cards rather than chosen/linked/multi-library subsets",
        spec.scope
    )))
}

/// Lower schema-v6 `discover` (CR 701.55 / CR 701.57) into [`Operation::Discover`].
///
/// The versioned Treasure rider binds its native token to the exact fixed-ceiling source.
pub(crate) fn lower_discover(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    use crate::lowering::cast_permissions::impulse::DiscoverAmountSpec;
    let spec = crate::lowering::cast_permissions::impulse::parse_discover(map, ctx.schema_version)?;
    if spec.schema_version == 2 {
        let DiscoverAmountSpec::Fixed(amount) = spec.amount else {
            return Err(err("tapped_treasure_difference requires a fixed Discover ceiling"));
        };
        if !targets.is_empty() || !super::super::super::context::is_spell_source(ctx)
            || ctx.current_instruction_index != Some(0) || ctx.has_instruction_children()
            || !ctx.has_capability("library.discover.tapped_treasure_difference")
            || !ctx.has_capability("library.discover.controller")
            || !ctx.current_ability.is_some_and(|ability| matches!(ability.effects.as_slice(),
                [effect] if effect.as_object() == Some(map)))
        {
            return Err(err("tapped_treasure_difference requires the exact untargeted Discover spell"));
        }
        let token = crate::lowering::tokens::lower_predefined_treasure_token(ctx, derivatives)?;
        return Ok(Operation::Discover {
            amount: _np_rules_native::game::artifacts::quantity::AmountExpr::Fixed(i32::from(amount)),
            tapped_treasure_difference: Some(token),
        });
    }
    match spec.amount {
        DiscoverAmountSpec::Fixed(n) => Ok(Operation::Discover {
            amount: _np_rules_native::game::artifacts::quantity::AmountExpr::Fixed(i32::from(n)),
            tapped_treasure_difference: None,
        }),
        DiscoverAmountSpec::Dynamic(dyn_spec) => {
            use _np_rules_native::game::artifacts::quantity::{AmountExpr, EffectiveStat, ObjectRead};
            if dyn_spec.kind == "scalar_effect_amount" && dyn_spec.schema_version == 1
                && dyn_spec.payload.get("origin").and_then(Value::as_str) == Some("source_characteristic")
                && dyn_spec.payload.get("characteristic").and_then(Value::as_str) == Some("toughness")
            {
                let expected = AmountExpr::SourceStat {
                    characteristic: EffectiveStat::Toughness, read: ObjectRead::CurrentOrDeparture,
                };
                if ctx.instruction_child_depth != 1 || !targets.is_empty() || ctx.current_mode.is_some()
                    || !["effect.choice.optional_fixed", "library.discover.controller",
                        "quantity_expression.declared_effect_amount", "quantity_expression.scalar_effect_amount",
                        "trigger.event.normalized_zone_change", "trigger.placement.apnap"]
                        .iter().all(|capability| ctx.has_capability(capability))
                    || !ctx.current_ability.is_some_and(|ability|
                        ability.event == "creature.dies.self" && ability.active_zone == "battlefield"
                            && ability.event_condition.as_ref().is_none_or(Value::is_null)
                            && ability.target_schema.is_none() && ability.modes.is_empty()
                            && ability.effects.as_slice() == [serde_json::json!({
                                "op":"offer_optional_effect","player":"$controller","effects":[map]
                            })])
                    || crate::lowering::quantities::amount_binding_id(&dyn_spec.payload)?.is_none()
                    || crate::lowering::quantities::lower_amount(&dyn_spec.payload, ctx.schema_version)? != expected
                {
                    return Err(err("Discover toughness requires its exact optional source death occurrence"));
                }
                return Ok(Operation::Discover { amount: expected, tapped_treasure_difference: None });
            }
            if dyn_spec.kind == "scalar_effect_amount" && dyn_spec.schema_version == 8 {
                let amount = crate::lowering::quantities::lower_amount(
                    &dyn_spec.payload,
                    ctx.schema_version,
                )?;
                if amount
                    == _np_rules_native::game::artifacts::quantity::AmountExpr::Captured(
                        _np_rules_native::game::artifacts::quantity::BoundAmountRef::CommittedCastManaValue,
                    )
                {
                    return Ok(Operation::Discover { amount, tapped_treasure_difference: None });
                }
            }
            Err(err(
                "opcode `discover` with dynamic amount expression is not yet supported by lower_discover",
            ))
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use super::super::mill::lower_mill;
    use super::super::top_order::tests::make_ctx_data;
    use super::super::top_order::{
        lower_choose_owner_library_position, lower_look_at_top, lower_order_library_top,
        lower_scry, lower_shuffle, lower_shuffle_controller_library,
    };
    use _np_rules_native::game::artifacts::{CardType, MillPlayer};
    use serde_json::json;

    #[test]
    fn entry_keep_one_mills_rest_with_private_controller_choice() {
        let op = json!({
            "op": "etb_look_top_keep_one_mill_rest",
            "etb_look_top_keep_one_mill_rest_version": 1,
            "etb_look_top_keep_one_mill_rest": {
                "controller": "$controller", "keep_count": 1, "look_count": 3,
                "public_reveal": false, "remainder_destination": "graveyard",
                "selected_destination": "library_top"
            }
        });
        let (record, prog) = make_ctx_data(
            "permanent.enter.self", "battlefield",
            vec!["library.select.fixed_controller", "zone.change.destination_replacement"],
            vec![op.clone()],
        );
        let base = LoweringContext::new(&record, &prog, 6);
        let ctx = base.for_ability(&prog.abilities[0]).unwrap().for_instruction(0);
        let lower = |value: &Value| {
            lower_keep_one_mill_rest(&ctx, value.as_object().unwrap(), &[], &mut vec![])
        };
        assert!(matches!(lower(&op).unwrap(), Operation::Library {
            instruction: LibraryInstruction::VariableSelection {
                look_count: AmountExpr::Fixed(3), minimum: 0,
                maximum: LibrarySelectionMax::Fixed(1),
                selected_destination: VariableSelectedDestination::LibraryTop,
                remainder_destination: LibraryRestDestination::Graveyard,
                public_reveal: false, ..
            },
        }));
        let mut foreign = op.clone();
        foreign["etb_look_top_keep_one_mill_rest"]["controller"] = json!("$target_player");
        assert!(lower(&foreign).is_err());
        let mut public = op;
        public["etb_look_top_keep_one_mill_rest"]["public_reveal"] = json!(true);
        assert!(lower(&public).is_err());
    }

    #[test]
    fn paid_mana_library_window_binds_only_the_exact_spell_receipt_shape() {
        let op = json!({
            "op": "variable_library_selection", "schema_version": 4,
            "look_count": {"kind": "actual_cast_mana_total", "schema_version": 1},
            "maximum": 2, "minimum": 2, "player": "$controller", "predicate_groups": [],
            "public_reveal": false, "selected_reveal": false, "selection_policy": "fixed_any",
            "remainder_destination": "library_bottom", "remainder_order": "random"
        });
        let lower = |effect: Value, event: &str, zone: &str| {
            let (record, prog) = make_ctx_data(event, zone,
                vec!["casting.payment.mana_unit_counts", "library.select.variable_controller"],
                vec![effect.clone()]);
            let base = LoweringContext::new(&record, &prog, 6);
            let ctx = base.for_ability(&prog.abilities[0]).unwrap().for_instruction(0);
            lower_variable_library_selection(&ctx, effect.as_object().unwrap(), &[], &mut vec![])
        };
        assert!(matches!(lower(op.clone(), "resolve", "stack").unwrap(),
            Operation::Library { instruction: LibraryInstruction::VariableSelection {
                look_count: AmountExpr::Captured(BoundAmountRef::CastManaSpentTotal), ..
            } }));
        assert!(lower(op.clone(), "permanent.enter.self", "battlefield").is_err());
        let mut malformed = op;
        malformed["minimum"] = json!(1);
        assert!(lower(malformed, "resolve", "stack").is_err());
    }

    #[test]
    fn defending_top_reveal_keeps_the_declared_attack_recipient() {
        let node = json!({
            "op":"fixed_library_selection","player":"$context.defending_player","schema_version":62
        });
        let (rec, prog) = make_ctx_data("creature.attacks", "battlefield",
            vec!["library.reveal.defending_player_land_hand"], vec![node.clone()]);
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base.for_ability(&prog.abilities[0]).unwrap();
        assert_eq!(lower_fixed_library_selection(&ctx, node.as_object().unwrap(), &[], &mut Vec::new()).unwrap(),
            Operation::Library { instruction: LibraryInstruction::RevealDefendingTopLandToHand });
        let mut controller = node;
        controller["player"] = json!("$controller");
        assert!(lower_fixed_library_selection(&ctx, controller.as_object().unwrap(), &[], &mut Vec::new()).is_err());
    }

    #[test]
    fn reveal_top_life_results_keep_the_damaged_player_distinct_from_the_recipients() {
        use _np_rules_native::game::artifacts::RevealedTopLife;
        for (event, field, version, value, result) in [
            ("damage.dealt.self", "life_gain", 13, "revealed_top_mana_value", RevealedTopLife::ControllerGain),
            ("damage.dealt", "life_result", 31, "lose_life_each_opponent", RevealedTopLife::OpponentsLose),
            ("step.begin", "life_result", 31, "drain_each_opponent", RevealedTopLife::OpponentsLoseControllerGains),
        ] {
            let mut node = json!({"op":"fixed_library_selection", "player":"$controller","schema_version":version});
            node[field] = json!(value);
            let (rec, prog) = make_ctx_data(event, "battlefield", vec![], vec![node.clone()]);
            let base = LoweringContext::new(&rec, &prog, 6);
            let ctx = base.for_ability(&prog.abilities[0]).unwrap();
            assert_eq!(lower_fixed_library_selection(&ctx, node.as_object().unwrap(), &[], &mut Vec::new()).unwrap(),
                Operation::Library { instruction: LibraryInstruction::RevealTopToHandLife { result } });
            node["player"] = json!("$context.target");
            assert!(lower_fixed_library_selection(&ctx, node.as_object().unwrap(), &[], &mut Vec::new()).is_err());
        }
    }

    #[test]
    fn reveal_top_life_loss_requires_own_untap_for_the_untap_clause() {
        let node = json!({"op":"fixed_library_selection","player":"$controller",
            "schema_version":13,"life_loss":"revealed_top_mana_value"});
        let (record, mut program) = make_ctx_data("permanent.untap","battlefield",vec![
            "library.select.fixed_controller","life.change.effect","trigger.effect.fixed_event",
            "trigger.event.normalized_public_action",
        ],vec![node.clone()]);
        program.abilities[0].coverage.push("current_ability_fragment_required".into());
        program.abilities[0].event_condition = Some(json!({"field":"card","op":"eq","value":"$source.ref"}));
        let lower = |program:&crate::lowering::input::CardProgram| {
            let base = LoweringContext::new(&record,program,6);
            let ctx = base.for_ability(&program.abilities[0]).unwrap().for_instruction(0);
            lower_fixed_library_selection(&ctx,node.as_object().unwrap(),&[],&mut vec![])
        };
        assert_eq!(lower(&program).unwrap(), Operation::Library {
            instruction: LibraryInstruction::RevealTopToHandLoseManaValue,
        });
        program.abilities[0].event_condition = Some(json!({"all":[]}));
        assert!(lower(&program).is_err());
    }

    #[test]
    fn reveal_top_life_loss_requires_the_exact_untargeted_upkeep_node() {
        let mut node = json!({
            "op": "fixed_library_selection",
            "player": "$controller",
            "schema_version": 13,
            "life_loss": "revealed_top_mana_value",
        });
        let (rec, prog) = make_ctx_data("step.begin", "battlefield", vec![], vec![node.clone()]);
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base.for_ability(&prog.abilities[0]).unwrap().for_instruction(0);
        let lower = |node: &Value, targets: &[TargetRequirement]| {
            lower_fixed_library_selection(&ctx, node.as_object().unwrap(), targets, &mut Vec::new())
        };
        assert_eq!(
            lower(&node, &[]).unwrap(),
            Operation::Library { instruction: LibraryInstruction::RevealTopToHandLoseManaValue }
        );
        assert!(lower(&node, &[TargetRequirement::Player]).is_err());
        node["repeat_revealed_top_hand_life"] = json!({"schema_version": 1});
        assert!(lower(&node, &[]).is_err());
    }

    #[test]
    fn fixed_library_selection_lowers_up_to_matching_single_and_any_of() {
        let single = json!({
            "op": "fixed_library_selection",
            "player": "$controller",
            "look_count": 5,
            "minimum": 0,
            "maximum": 1,
            "predicate_groups": [[{
                "zones": ["library"],
                "types_any": ["creature"],
                "types_all": [],
                "excluded_types": [],
                "subtypes_all": [],
                "supertypes_all": [],
                "colors_all": [],
                "colors_any": [],
                "keywords_all": [],
                "controller": null,
                "owner": null,
                "token": null,
                "tapped": null,
                "include_phased_out": false,
                "known_to_actor": null,
                "exclude_ref": null
            }]],
            "selection_policy": "up_to_matching",
            "remainder_destination": "library_bottom",
            "remainder_order": "random",
            "public_reveal": false,
            "selected_reveal": true
        });
        let (rec, prog) = make_ctx_data(
            "permanent.enter.self",
            "battlefield",
            vec!["library.select.fixed_controller"],
            vec![single.clone()],
        );
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        let mut derivs = Vec::new();
        match lower_fixed_library_selection(&ctx, single.as_object().unwrap(), &[], &mut derivs)
            .unwrap()
        {
            Operation::Library {
                instruction:
                    LibraryInstruction::Selection {
                        selection:
                            LibrarySelection::TopFilteredToHandAndRest {
                                look_count,
                                minimum,
                                maximum,
                                predicate,
                                rest,
                                random_remainder,
                                selected_reveal,
                                public_reveal,
                            },
                    },
            } => {
                assert_eq!((look_count, minimum, maximum), (5, 0, 1));
                assert_eq!(predicate.zones, vec![Zone::Library]);
                assert_eq!(predicate.types_any, vec![CardType::Creature]);
                assert!(predicate.any_of.is_empty());
                assert_eq!(rest, LibraryRestDestination::Bottom);
                assert!(random_remainder);
                assert!(selected_reveal);
                assert!(!public_reveal);
            }
            other => panic!("unexpected operation: {other:?}"),
        }

        // Union predicate group -> ObjectPredicate::any_of
        let mut union = single.clone();
        union["predicate_groups"] = json!([[
            { "zones": ["library"], "subtypes_any": ["elf"] },
            { "zones": ["library"], "subtypes_any": ["warrior"] }
        ]]);
        match lower_fixed_library_selection(&ctx, union.as_object().unwrap(), &[], &mut derivs)
            .unwrap()
        {
            Operation::Library {
                instruction:
                    LibraryInstruction::Selection {
                        selection: LibrarySelection::TopFilteredToHandAndRest { predicate, .. },
                    },
            } => {
                assert_eq!(predicate.zones, vec![Zone::Library]);
                assert_eq!(predicate.any_of.len(), 2);
            }
            other => panic!("unexpected operation: {other:?}"),
        }

        // Fixed random bottom (Dovin, Grand Arbiter shape)
        let dovin = json!({
            "op": "fixed_library_selection",
            "player": "$controller",
            "look_count": 10,
            "minimum": 3,
            "maximum": 3,
            "predicate_groups": [],
            "selection_policy": "fixed_any",
            "remainder_destination": "library_bottom",
            "remainder_order": "random",
            "public_reveal": false,
            "selected_reveal": false
        });
        assert!(matches!(
            lower_fixed_library_selection(&ctx, dovin.as_object().unwrap(), &[], &mut derivs)
                .unwrap(),
            Operation::Library {
                instruction: LibraryInstruction::Selection {
                    selection: LibrarySelection::TopFilteredToHandAndRest {
                        look_count: 10,
                        minimum: 3,
                        maximum: 3,
                        random_remainder: true,
                        ..
                    },
                },
            }
        ));

        // Wire all_matching (TopAllMatchingToHandAndRest) and optional_slots (TopOptionalSlotsToHandAndRest);
        // keep hideaway selected_destination failing closed.
        let mut all_matching = single.clone();
        all_matching["selection_policy"] = json!("all_matching");
        all_matching["maximum"] = json!(5);
        all_matching["remainder_order"] = json!("chosen");
        all_matching["selected_reveal"] = json!(false);
        all_matching["public_reveal"] = json!(true);
        assert!(matches!(
            lower_fixed_library_selection(
                &ctx,
                all_matching.as_object().unwrap(),
                &[],
                &mut derivs,
            )
            .unwrap(),
            Operation::Library {
                instruction: LibraryInstruction::Selection {
                    selection: LibrarySelection::TopAllMatchingToHandAndRest {
                        look_count: 5,
                        rest: LibraryRestDestination::Bottom,
                        public_reveal: true,
                        ..
                    },
                },
            }
        ));

        let mut optional_slots = single.clone();
        optional_slots["selection_policy"] = json!("optional_slots");
        optional_slots["minimum"] = json!(0);
        optional_slots["maximum"] = json!(2);
        optional_slots["predicate_groups"] = json!([
            [{ "zones": ["library"], "types_any": ["creature"] }],
            [{ "zones": ["library"], "types_any": ["land"] }]
        ]);
        assert!(matches!(
            lower_fixed_library_selection(
                &ctx,
                optional_slots.as_object().unwrap(),
                &[],
                &mut derivs,
            )
            .unwrap(),
            Operation::Library {
                instruction: LibraryInstruction::Selection {
                    selection: LibrarySelection::TopOptionalSlotsToHandAndRest {
                        look_count: 5,
                        rest: LibraryRestDestination::Bottom,
                        random_remainder: true,
                        selected_reveal: true,
                        public_reveal: false,
                        ref slot_predicates,
                    },
                },
            } if slot_predicates.len() == 2
        ));

        let mut hideaway = single;
        hideaway["selected_destination"] = json!("exile_face_down_hideaway");
        assert!(
            lower_fixed_library_selection(&ctx, hideaway.as_object().unwrap(), &[], &mut derivs)
                .is_err()
        );
    }

    #[test]
    fn impulse_order_shuffle_and_gap_stubs() {
        let act = json!({
            "op": "fixed_impulse_access",
            "player": "$controller",
            "count": 3,
            "duration": "until_end_of_turn"
        });
        let (rec, prog) = make_ctx_data(
            "resolve",
            "stack",
            vec!["zone.impulse_access.fixed"],
            vec![act.clone()],
        );
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        let mut derivs = Vec::new();
        assert_eq!(
            lower_fixed_impulse_access(&ctx, act.as_object().unwrap(), &[], &mut derivs).unwrap(),
            Operation::Library {
                instruction: LibraryInstruction::ExileTopAndPermit {
                    count: 3,
                    graveyard_free: false,
                    duration: ImpulseDuration::ThisTurn,
                },
            }
        );

        let next_end = json!({
            "op": "fixed_impulse_access",
            "player": "$controller",
            "count": 2,
            "duration": "until_next_end_step"
        });
        assert_eq!(
            lower_fixed_impulse_access(&ctx, next_end.as_object().unwrap(), &[], &mut derivs)
                .unwrap(),
            Operation::Library {
                instruction: LibraryInstruction::ExileTopAndPermit {
                    count: 2,
                    graveyard_free: false,
                    duration: ImpulseDuration::UntilNextEndStep,
                },
            }
        );

        // Order top & shuffle on activated ability
        let (act_rec, act_prog) = make_ctx_data("activate", "battlefield", vec![], vec![]);
        let act_base = LoweringContext::new(&act_rec, &act_prog, 6);
        let act_ctx = act_base
            .for_ability(&act_prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        let order = json!({ "op": "order_library_top", "player": "$controller", "count": 3 });
        assert_eq!(
            lower_order_library_top(&act_ctx, order.as_object().unwrap(), &[], &mut derivs)
                .unwrap(),
            Operation::Library {
                instruction: LibraryInstruction::Selection {
                    selection: LibrarySelection::OrderTop { count: 3 },
                },
            }
        );
        let shuf = json!({ "op": "shuffle_controller_library", "player": "$controller" });
        assert_eq!(
            lower_shuffle_controller_library(&act_ctx, shuf.as_object().unwrap(), &[], &mut derivs)
                .unwrap(),
            Operation::Library {
                instruction: LibraryInstruction::Shuffle,
            }
        );
        let target_shuf = json!({
            "op": "shuffle_controller_library",
            "player": "$target.0",
            "target_library_shuffle_version": 1
        });
        assert!(
            lower_shuffle_controller_library(
                &act_ctx,
                target_shuf.as_object().unwrap(),
                &[],
                &mut derivs,
            )
            .is_err()
        );

        // Fail-closed gap stubs
        let empty = Map::new();
        assert!(lower_shuffle(&act_ctx, &empty, &[], &mut derivs).is_err());
        assert!(lower_exile_top(&act_ctx, &empty, &[], &mut derivs).is_err());
        assert!(lower_reveal_until(&act_ctx, &empty, &[], &mut derivs).is_err());
        assert!(lower_look_at_top(&act_ctx, &empty, &[], &mut derivs).is_err());
    }

    #[test]
    fn fixed_impulse_access_allows_counts_above_three_in_v6() {
        let escape = json!({
            "op": "fixed_impulse_access",
            "player": "$controller",
            "count": 5,
            "duration": "until_end_of_next_turn"
        });
        let (rec, prog) = make_ctx_data(
            "resolve",
            "stack",
            vec!["zone.impulse_access.fixed"],
            vec![escape.clone()],
        );
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        let mut derivs = Vec::new();
        assert_eq!(
            lower_fixed_impulse_access(&ctx, escape.as_object().unwrap(), &[], &mut derivs)
                .unwrap(),
            Operation::Library {
                instruction: LibraryInstruction::ExileTopAndPermit {
                    count: 5,
                    graveyard_free: false,
                    duration: ImpulseDuration::UntilEndOfNextTurn,
                },
            }
        );

        let chandra = json!({
            "op": "fixed_impulse_access",
            "player": "$controller",
            "count": 7,
            "duration": "until_end_of_turn"
        });
        let (act_rec, act_prog) = make_ctx_data(
            "activate",
            "battlefield",
            vec!["zone.impulse_access.fixed"],
            vec![chandra.clone()],
        );
        let act_base = LoweringContext::new(&act_rec, &act_prog, 6);
        let act_ctx = act_base
            .for_ability(&act_prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        assert_eq!(
            lower_fixed_impulse_access(&act_ctx, chandra.as_object().unwrap(), &[], &mut derivs)
                .unwrap(),
            Operation::Library {
                instruction: LibraryInstruction::ExileTopAndPermit {
                    count: 7,
                    graveyard_free: false,
                    duration: ImpulseDuration::ThisTurn,
                },
            }
        );
    }

    #[test]
    fn v6_controller_library_ops_allow_targeted_multi_clause_spells() {
        let mut derivs = Vec::new();

        // Ral's Outburst shape: targeted damage spell + controller fixed_library_selection
        let rals = json!({
            "op": "fixed_library_selection",
            "player": "$controller",
            "look_count": 2,
            "minimum": 1,
            "maximum": 1,
            "predicate_groups": [],
            "selection_policy": "fixed_any",
            "remainder_destination": "graveyard",
            "remainder_order": "chosen",
            "public_reveal": false,
            "selected_reveal": false
        });
        let (rec, prog) = make_ctx_data(
            "resolve",
            "stack",
            vec!["library.select.fixed_controller"],
            vec![rals.clone()],
        );
        let v6_base = LoweringContext::new(&rec, &prog, 6);
        let v6_ctx = v6_base
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        assert_eq!(
            lower_fixed_library_selection(
                &v6_ctx,
                rals.as_object().unwrap(),
                &[TargetRequirement::Creature],
                &mut derivs,
            )
            .unwrap(),
            Operation::Library {
                instruction: LibraryInstruction::Selection {
                    selection: LibrarySelection::TopToHandAndRest {
                        look: 2,
                        take: 1,
                        rest: LibraryRestDestination::Graveyard,
                    },
                },
            }
        );
        let v5_base = LoweringContext::new(&rec, &prog, 5);
        let v5_ctx = v5_base
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        assert!(
            lower_fixed_library_selection(
                &v5_ctx,
                rals.as_object().unwrap(),
                &[TargetRequirement::Creature],
                &mut derivs,
            )
            .is_err()
        );

        // Blazing Crescendo shape: targeted creature spell + controller impulse access
        let crescendo = json!({
            "op": "fixed_impulse_access",
            "player": "$controller",
            "count": 1,
            "duration": "until_end_of_next_turn"
        });
        assert_eq!(
            lower_fixed_impulse_access(
                &v6_ctx,
                crescendo.as_object().unwrap(),
                &[TargetRequirement::Creature],
                &mut derivs,
            )
            .unwrap(),
            Operation::Library {
                instruction: LibraryInstruction::ExileTopAndPermit {
                    count: 1,
                    graveyard_free: false,
                    duration: ImpulseDuration::UntilEndOfNextTurn,
                },
            }
        );
        assert!(
            lower_fixed_impulse_access(
                &v5_ctx,
                crescendo.as_object().unwrap(),
                &[TargetRequirement::Creature],
                &mut derivs,
            )
            .is_err()
        );

        // Discombobulate shape: targeted counterspell + controller order_library_top
        let discomb = json!({
            "op": "order_library_top",
            "player": "$controller",
            "count": 4
        });
        assert_eq!(
            lower_order_library_top(
                &v6_ctx,
                discomb.as_object().unwrap(),
                &[TargetRequirement::Player],
                &mut derivs,
            )
            .unwrap(),
            Operation::Library {
                instruction: LibraryInstruction::Selection {
                    selection: LibrarySelection::OrderTop { count: 4 },
                },
            }
        );
        assert!(
            lower_order_library_top(
                &v5_ctx,
                discomb.as_object().unwrap(),
                &[TargetRequirement::Player],
                &mut derivs,
            )
            .is_err()
        );
    }

    #[test]
    fn wave7b_admitted_hand_graveyard_and_trigger_events() {
        let mut derivs = Vec::new();
        let waker = json!({
            "op": "fixed_library_selection",
            "player": "$controller",
            "look_count": 2,
            "minimum": 1,
            "maximum": 1,
            "predicate_groups": [],
            "selection_policy": "fixed_any",
            "remainder_destination": "graveyard",
            "remainder_order": "chosen",
            "public_reveal": false,
            "selected_reveal": false
        });
        for (event, zone) in [
            ("activate", "hand"),
            ("activate", "graveyard"),
            ("permanent.graveyard", "battlefield"),
            ("creature.becomes_blocked", "battlefield"),
            ("life.lost", "battlefield"),
            ("card.cycled.self", "hand"),
        ] {
            let (rec, prog) = make_ctx_data(
                event,
                zone,
                vec!["library.select.fixed_controller"],
                vec![waker.clone()],
            );
            let base = LoweringContext::new(&rec, &prog, 6);
            let ctx = base
                .for_ability(&prog.abilities[0])
                .unwrap()
                .for_instruction(0);
            assert!(
                lower_fixed_library_selection(&ctx, waker.as_object().unwrap(), &[], &mut derivs)
                    .is_ok(),
                "expected ({event}, {zone}) to be admitted"
            );
        }
    }

    #[test]
    fn wave7o_saga_chapters_mill_players_and_impulse_hidden_clauses() {
        let mut derivs = Vec::new();

        // 1. Saga chapters 1..=5 on battlefield admit mill/scry/surveil/impulse/selection
        //    (Tymaret Calls the Dead I & II mill 3; chapter III dynamic scry X fails closed).
        let mill3 = json!({ "op": "mill", "player": "$controller", "count": 3 });
        for event in [
            "saga.chapter.1",
            "saga.chapter.2",
            "saga.chapter.3",
            "saga.chapter.4",
            "saga.chapter.5",
        ] {
            let (rec, prog) = make_ctx_data(
                event,
                "battlefield",
                vec!["zone.mill.fixed"],
                vec![mill3.clone()],
            );
            let base = LoweringContext::new(&rec, &prog, 6);
            let ctx = base
                .for_ability(&prog.abilities[0])
                .unwrap()
                .for_instruction(0);
            assert_eq!(
                lower_mill(&ctx, mill3.as_object().unwrap(), &[], &mut derivs).unwrap(),
                Operation::Library {
                    instruction: LibraryInstruction::Mill {
                        count: 3,
                        player: MillPlayer::Controller,
                    },
                },
                "expected {event} to admit mill 3"
            );
        }
        let dyn_scry = json!({
            "op": "scry",
            "player": "$controller",
            "count": { "kind": "public_query_effect_amount" }
        });
        let (srec, sprog) = make_ctx_data(
            "saga.chapter.3",
            "battlefield",
            vec!["library.scry.fixed_controller"],
            vec![dyn_scry.clone()],
        );
        let sbase = LoweringContext::new(&srec, &sprog, 6);
        let sctx = sbase
            .for_ability(&sprog.abilities[0])
            .unwrap()
            .for_instruction(0);
        assert!(
            lower_scry(&sctx, dyn_scry.as_object().unwrap(), &[], &mut derivs)
                .unwrap_err()
                .message
                .contains("dynamic count")
        );

        // 2. mill `players: "$targets"` (Court of Cunning, Tinybones Joins Up, Riverchurn Monument, Singularity Rupture) fails closed explicitly.
        let multi_mill = json!({ "op": "mill", "players": "$targets", "count": 2 });
        let (mrec, mprog) = make_ctx_data(
            "step.begin",
            "battlefield",
            vec!["zone.mill.fixed"],
            vec![multi_mill.clone()],
        );
        let mbase = LoweringContext::new(&mrec, &mprog, 6);
        let mctx = mbase
            .for_ability(&mprog.abilities[0])
            .unwrap()
            .for_instruction(0);
        assert!(
            lower_mill(
                &mctx,
                multi_mill.as_object().unwrap(),
                &[TargetRequirement::Player],
                &mut derivs,
            )
            .unwrap_err()
            .message
            .contains("players")
        );

        // 3. fixed_impulse_access schema_version 9/13/15/18/22 all fail closed on hidden clauses.
        for (sv, count, expected_substr) in [
            (9, 1, "Urza"),
            (13, 3, "Glimpse the Impossible"),
            (15, 2, "Bonehoard Dracosaur"),
            (18, 1, "Mind's Desire"),
            (22, 1, "Tavern Brawler"),
        ] {
            let eff = json!({
                "op": "fixed_impulse_access",
                "player": "$controller",
                "count": count,
                "duration": "until_end_of_turn",
                "schema_version": sv
            });
            let (irec, iprog) = make_ctx_data(
                "resolve",
                "stack",
                vec!["zone.impulse_access.fixed"],
                vec![eff.clone()],
            );
            let ibase = LoweringContext::new(&irec, &iprog, 6);
            let ictx = ibase
                .for_ability(&iprog.abilities[0])
                .unwrap()
                .for_instruction(0);
            let msg = lower_fixed_impulse_access(&ictx, eff.as_object().unwrap(), &[], &mut derivs)
                .unwrap_err()
                .message;
            assert!(
                msg.contains("hidden clause") && msg.contains(expected_substr),
                "unexpected error for schema_version {sv}: {msg}"
            );
        }
    }

    #[test]
    fn wave7r_counter_and_leave_graveyard_events_and_impulse_sv_10_23() {
        let mut derivs = Vec::new();

        // 1. Accept: counter.put (The Powerful Dragon shape) -> ExileTopAndPermit ThisTurn.
        let impulse1 = json!({
            "op": "fixed_impulse_access",
            "player": "$controller",
            "count": 1,
            "duration": "until_end_of_turn"
        });
        let (prec, pprog) = make_ctx_data(
            "counter.put",
            "battlefield",
            vec!["zone.impulse_access.fixed"],
            vec![impulse1.clone()],
        );
        let pbase = LoweringContext::new(&prec, &pprog, 6);
        let pctx = pbase
            .for_ability(&pprog.abilities[0])
            .unwrap()
            .for_instruction(0);
        assert_eq!(
            lower_fixed_impulse_access(&pctx, impulse1.as_object().unwrap(), &[], &mut derivs)
                .unwrap(),
            Operation::Library {
                instruction: LibraryInstruction::ExileTopAndPermit {
                    count: 1,
                    graveyard_free: false,
                    duration: ImpulseDuration::ThisTurn,
                },
            }
        );

        // 2. Accept: counter.removed (Regenerations Restored) and card.leave_graveyard (Stonebound Mentor) -> Scry 1.
        let scry1 = json!({ "op": "scry", "player": "$controller", "count": 1 });
        for event in ["counter.removed", "card.leave_graveyard"] {
            let (rec, prog) = make_ctx_data(
                event,
                "battlefield",
                vec!["library.scry.fixed_controller"],
                vec![scry1.clone()],
            );
            let base = LoweringContext::new(&rec, &prog, 6);
            let ctx = base
                .for_ability(&prog.abilities[0])
                .unwrap()
                .for_instruction(0);
            assert_eq!(
                lower_scry(&ctx, scry1.as_object().unwrap(), &[], &mut derivs).unwrap(),
                Operation::Library {
                    instruction: LibraryInstruction::Scry { count: 1 },
                },
                "expected ({event}, battlefield) to admit scry 1"
            );
        }

        // 3. Adjacent reject: exile-zone counter.removed and unadmitted trigger events.
        for (event, zone) in [
            ("counter.removed", "exile"),
            ("permanent.untap", "battlefield"),
            ("card.discarded.batch", "battlefield"),
        ] {
            let (rec, prog) = make_ctx_data(
                event,
                zone,
                vec!["library.scry.fixed_controller"],
                vec![scry1.clone()],
            );
            let base = LoweringContext::new(&rec, &prog, 6);
            let ctx = base
                .for_ability(&prog.abilities[0])
                .unwrap()
                .for_instruction(0);
            assert!(
                lower_scry(&ctx, scry1.as_object().unwrap(), &[], &mut derivs).is_err(),
                "expected ({event}, {zone}) to be rejected"
            );
        }

        // 4. Fail closed: fixed_impulse_access schema_version 10 (Ral, Leyline Prodigy) & 23 (Rundvelt Hordemaster).
        for (sv, count, duration, expected_substr) in [
            (10, 8, "until_end_of_turn", "Ral, Leyline Prodigy"),
            (23, 1, "until_end_of_next_turn", "Rundvelt Hordemaster"),
        ] {
            let eff = json!({
                "op": "fixed_impulse_access",
                "player": "$controller",
                "count": count,
                "duration": duration,
                "schema_version": sv
            });
            let (irec, iprog) = make_ctx_data(
                "resolve",
                "stack",
                vec!["zone.impulse_access.fixed"],
                vec![eff.clone()],
            );
            let ibase = LoweringContext::new(&irec, &iprog, 6);
            let ictx = ibase
                .for_ability(&iprog.abilities[0])
                .unwrap()
                .for_instruction(0);
            let msg = lower_fixed_impulse_access(&ictx, eff.as_object().unwrap(), &[], &mut derivs)
                .unwrap_err()
                .message;
            assert!(
                msg.contains("hidden clause") && msg.contains(expected_substr),
                "unexpected error for schema_version {sv}: {msg}"
            );
        }
    }

    #[test]
    fn wave8m_v6_wired_validators_fail_closed_with_exact_diagnostics() {
        let mut derivs = Vec::new();
        let (rec, prog) = make_ctx_data(
            "resolve",
            "stack",
            vec!["zone.mill.fixed", "library.select.fixed_controller"],
            vec![],
        );
        let v6_base = LoweringContext::new(&rec, &prog, 6);
        let v6_ctx = v6_base
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        let v5_base = LoweringContext::new(&rec, &prog, 5);
        let v5_ctx = v5_base
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);

        let exile_top = json!({
            "op": "exile_top_library_card",
            "player": "$context.target",
            "linked_exile_play": {
                "schema_version": 1,
                "binding_id": "ability-exile:cd3bdabc61de178c12ef4f06",
                "mode": "combat_damage_player_top"
            }
        });
        assert!(
            lower_exile_top(&v6_ctx, exile_top.as_object().unwrap(), &[], &mut derivs)
                .unwrap_err()
                .message
                .contains("linked_exile_play")
        );

        let reveal_until = json!({
            "op": "reveal_until_library_selection",
            "schema_version": 1,
            "player": "$controller",
            "predicate_groups": [[{"types_any": ["land"]}]],
            "selection": "matching",
            "stop_count": 1,
            "selected_destination": "hand",
            "entry_tapped": false,
            "remainder_destination": "library_bottom",
            "remainder_order": "random"
        });
        assert!(matches!(
            lower_reveal_until(&v6_ctx, reveal_until.as_object().unwrap(), &[], &mut derivs)
                .unwrap(),
            Operation::Library {
                instruction: LibraryInstruction::RevealUntil { .. }
            }
        ));

        let var_sel = json!({
            "op": "variable_library_selection",
            "schema_version": 1,
            "player": "$controller",
            "look_count": { "kind": "cast_x_effect_amount", "coefficient": 1, "schema_version": 1 },
            "minimum": 0,
            "maximum": "all_looked",
            "predicate_groups": [],
            "public_reveal": false,
            "selected_reveal": false,
            "selection_policy": "up_to_any",
            "remainder_destination": "library_bottom",
            "remainder_order": "random"
        });
        assert!(
            lower_variable_library_selection(
                &v5_ctx,
                var_sel.as_object().unwrap(),
                &[],
                &mut derivs
            )
            .is_err()
        );
        assert!(matches!(
            lower_variable_library_selection(
                &v6_ctx,
                var_sel.as_object().unwrap(),
                &[],
                &mut derivs
            )
            .unwrap(),
            Operation::Library {
                instruction: LibraryInstruction::VariableSelection {
                    minimum: 0,
                    maximum: LibrarySelectionMax::AllLooked,
                    selection_policy: VariableSelectionPolicy::UpToAny,
                    selected_destination: VariableSelectedDestination::Hand,
                    entry_tapped: false,
                    public_reveal: false,
                    selected_reveal: false,
                    remainder_destination: LibraryRestDestination::Bottom,
                    remainder_order: RemainderOrder::Random,
                    ..
                },
            }
        ));
        let mut var_sel_kicked = var_sel;
        var_sel_kicked["kicked"] = json!("$context.kicked");
        assert!(
            lower_variable_library_selection(
                &v6_ctx,
                var_sel_kicked.as_object().unwrap(),
                &[],
                &mut derivs
            )
            .unwrap_err()
            .message
            .contains("kicked")
        );

        // Worldly Counsel: domain distinct_basic_land_types, fixed_any 1..1, library_bottom/chosen.
        let worldly_counsel = json!({
            "op": "variable_library_selection",
            "schema_version": 1,
            "player": "$controller",
            "look_count": {
                "binding_id": "front:front:n1:x:4bb7d6aad632cf531b332b5b",
                "coefficient": 1,
                "kind": "public_query_effect_amount",
                "quantity": {
                    "counter_name": null,
                    "exclude_attached_object": false,
                    "exclude_source": false,
                    "mana_colors": [],
                    "multiplier": 1,
                    "offset": 0,
                    "query": {
                        "colors_all": [],
                        "colors_any": [],
                        "controller": null,
                        "exclude_ref": null,
                        "excluded_types": [],
                        "include_phased_out": false,
                        "keywords_all": [],
                        "known_to_actor": null,
                        "owner": null,
                        "subtypes_all": [],
                        "supertypes_all": [],
                        "tapped": null,
                        "token": null,
                        "types_all": ["land"],
                        "types_any": [],
                        "zones": ["battlefield"]
                    },
                    "reduction": "distinct_basic_land_types",
                    "schema_version": 2,
                    "scope": "controller_zone"
                },
                "schema_version": 2
            },
            "minimum": 1,
            "maximum": 1,
            "predicate_groups": [],
            "public_reveal": false,
            "selected_reveal": false,
            "selection_policy": "fixed_any",
            "remainder_destination": "library_bottom",
            "remainder_order": "chosen"
        });
        assert!(matches!(
            lower_variable_library_selection(
                &v6_ctx,
                worldly_counsel.as_object().unwrap(),
                &[],
                &mut derivs
            )
            .unwrap(),
            Operation::Library {
                instruction: LibraryInstruction::VariableSelection {
                    minimum: 1,
                    maximum: LibrarySelectionMax::Fixed(1),
                    selection_policy: VariableSelectionPolicy::FixedAny,
                    selected_destination: VariableSelectedDestination::Hand,
                    remainder_destination: LibraryRestDestination::Bottom,
                    remainder_order: RemainderOrder::Chosen,
                    ..
                },
            }
        ));

        // Thassa's Oracle: devotion-to-blue stage="inspect" lowers to Sequence([VariableSelection, Conditional(Devotion>=Lib, [WinGame])])
        let (etb_rec, etb_prog) = make_ctx_data(
            "permanent.enter.self",
            "battlefield",
            vec![
                "effect.player.game_win",
                "library.select.devotion_top_then_win",
                "library.select.fixed_controller",
                "library.select.variable_controller",
                "quantity_expression.public_query_effect_amount",
                "state_query.devotion.current",
            ],
            vec![],
        );
        let etb_base = LoweringContext::new(&etb_rec, &etb_prog, 6);
        let etb_ctx = etb_base
            .for_ability(&etb_prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        let thassas_oracle = json!({
            "op": "variable_library_selection",
            "schema_version": 5,
            "player": "$controller",
            "look_count": {
                "coefficient": 1,
                "kind": "public_query_effect_amount",
                "quantity": {
                    "counter_name": null,
                    "exclude_attached_object": false,
                    "exclude_source": false,
                    "mana_colors": ["U"],
                    "multiplier": 1,
                    "offset": 0,
                    "query": {
                        "colors_all": [],
                        "colors_any": [],
                        "controller": null,
                        "exclude_ref": null,
                        "excluded_types": [],
                        "include_phased_out": false,
                        "keywords_all": [],
                        "known_to_actor": null,
                        "owner": null,
                        "subtypes_all": [],
                        "supertypes_all": [],
                        "tapped": null,
                        "token": null,
                        "types_all": [],
                        "types_any": [],
                        "zones": ["battlefield"]
                    },
                    "reduction": "devotion",
                    "schema_version": 2,
                    "scope": "controller_zone"
                },
                "schema_version": 1
            },
            "minimum": 0,
            "maximum": 1,
            "predicate_groups": [],
            "public_reveal": false,
            "selected_reveal": false,
            "selection_policy": "up_to_any",
            "selected_destination": "library_top",
            "remainder_destination": "library_bottom",
            "remainder_order": "random",
            "stage": "inspect"
        });
        match lower_variable_library_selection(
            &etb_ctx,
            thassas_oracle.as_object().unwrap(),
            &[],
            &mut derivs,
        )
        .unwrap()
        {
            Operation::Sequence { body } => {
                assert_eq!(body.len(), 2);
                assert!(matches!(
                    body[0],
                    Operation::Library {
                        instruction: LibraryInstruction::VariableSelection {
                            selected_destination: VariableSelectedDestination::LibraryTop,
                            remainder_order: RemainderOrder::Random,
                            ..
                        }
                    }
                ));
                assert!(matches!(
                    body[1],
                    Operation::Conditional {
                        condition: EffectCondition::PublicCondition(
                            PublicCondition::ControllerDevotionAtLeastLibrarySize {
                                color: _np_rules_native::game::artifacts::ManaColor::Blue,
                            }
                        ),
                        ..
                    }
                ));
            }
            other => panic!("expected Thassa's Oracle sequence, got {other:?}"),
        }

        // Gishath: mana_value_limit=null must be accepted (not rejected as Some(Value::Null)).
        let (dmg_rec, dmg_prog) = make_ctx_data(
            "damage.dealt.self",
            "battlefield",
            vec!["library.select.fixed_controller", "library.select.variable_controller"],
            vec![],
        );
        let dmg_base = LoweringContext::new(&dmg_rec, &dmg_prog, 6);
        let dmg_ctx = dmg_base
            .for_ability(&dmg_prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        let gishath = json!({
            "op": "variable_library_selection",
            "schema_version": 8,
            "player": "$controller",
            "look_count": {
                "binding_id": null,
                "characteristic": null,
                "coefficient": 1,
                "history_fact": null,
                "kind": "scalar_effect_amount",
                "origin": "committed_event_amount",
                "schema_version": 1
            },
            "minimum": 0,
            "maximum": "all_looked",
            "predicate_groups": [[{
                "colorless": null,
                "colors_all": [],
                "colors_any": [],
                "controller": null,
                "exclude_ref": null,
                "excluded_subtypes": [],
                "excluded_types": [],
                "include_phased_out": false,
                "keywords_all": [],
                "known_to_actor": null,
                "owner": null,
                "state_predicate": null,
                "subtypes_all": [],
                "subtypes_any": ["dinosaur"],
                "supertypes_all": [],
                "tapped": null,
                "token": null,
                "types_all": ["creature"],
                "types_any": [],
                "zones": ["library"]
            }]],
            "public_reveal": true,
            "selected_reveal": false,
            "selection_policy": "up_to_matching",
            "selected_destination": "battlefield",
            "entry_tapped": false,
            "mana_value_limit": null,
            "remainder_destination": "library_bottom",
            "remainder_order": "random"
        });
        assert!(matches!(
            lower_variable_library_selection(
                &dmg_ctx,
                gishath.as_object().unwrap(),
                &[],
                &mut derivs
            )
            .unwrap(),
            Operation::Library {
                instruction: LibraryInstruction::VariableSelection {
                    selected_destination: VariableSelectedDestination::Battlefield,
                    public_reveal: true,
                    maximum: LibrarySelectionMax::AllLooked,
                    ..
                }
            }
        ));
        let mut gishath_mv = gishath;
        gishath_mv["mana_value_limit"] = json!({"max": 3});
        assert!(
            lower_variable_library_selection(
                &dmg_ctx,
                gishath_mv.as_object().unwrap(),
                &[],
                &mut derivs
            )
            .unwrap_err()
            .message
            .contains("mana_value_limit")
        );

        // Consult the Star Charts: kicked lowers to PaidKicker conditional (2 vs 1).
        let consult = json!({
            "op": "variable_library_selection",
            "schema_version": 7,
            "player": "$controller",
            "look_count": {
                "coefficient": 1,
                "kind": "public_query_effect_amount",
                "quantity": {
                    "counter_name": null,
                    "exclude_attached_object": false,
                    "exclude_source": false,
                    "query": {
                        "colors_all": [],
                        "colors_any": [],
                        "controller": null,
                        "exclude_ref": null,
                        "excluded_types": [],
                        "include_phased_out": false,
                        "keywords_all": [],
                        "known_to_actor": null,
                        "owner": null,
                        "subtypes_all": [],
                        "supertypes_all": [],
                        "tapped": null,
                        "token": null,
                        "types_all": ["land"],
                        "types_any": [],
                        "zones": ["battlefield"]
                    },
                    "schema_version": 1,
                    "scope": "controller_zone"
                },
                "schema_version": 1
            },
            "minimum": 1,
            "maximum": 1,
            "predicate_groups": [],
            "public_reveal": false,
            "selected_reveal": false,
            "selection_policy": "fixed_any",
            "remainder_destination": "library_bottom",
            "remainder_order": "random",
            "kicked": "$context.kicked"
        });
        assert!(matches!(
            lower_variable_library_selection(
                &v6_ctx,
                consult.as_object().unwrap(),
                &[],
                &mut derivs
            )
            .unwrap(),
            Operation::Conditional {
                condition: EffectCondition::PaidKicker,
                ..
            }
        ));

        let wheel = json!({
            "op": "discard_hands_then_draw",
            "schema_version": 1,
            "actor": "$controller",
            "players": "all",
            "reduction": "greatest",
            "offset": 0
        });
        assert!(
            lower_discard_hands_then_draw(&v6_ctx, wheel.as_object().unwrap(), &[], &mut derivs)
                .unwrap_err()
                .message
                .contains("DiscardHands")
        );

        let chosen_imp = json!({
            "op": "exile_fixed_library_tops_and_cast",
            "schema_version": 2,
            "player": "$controller",
            "scope": "controller_chosen_impulse",
            "count": 2,
            "duration": "until_end_of_next_turn"
        });
        assert_eq!(
            lower_exile_fixed_library_tops_and_cast(
                &v6_ctx,
                chosen_imp.as_object().unwrap(),
                &[],
                &mut derivs,
            )
            .unwrap(),
            Operation::ExileTopAndChooseForPlay {
                count: 2,
                duration: ImpulseDuration::UntilEndOfNextTurn,
            }
        );
        let each_lib = json!({
            "op": "exile_fixed_library_tops_and_cast",
            "schema_version": 1,
            "player": "$controller",
            "scope": "each_library",
            "supplier": null,
            "decline": null
        });
        assert!(
            lower_exile_fixed_library_tops_and_cast(
                &v6_ctx,
                each_lib.as_object().unwrap(),
                &[],
                &mut derivs,
            )
            .unwrap_err()
            .message
            .contains("each_library")
        );

        let lib_pos = json!({
            "op": "choose_owner_library_position",
            "schema_version": 1,
            "card": "$target.0",
            "player": {
                "schema_version": 1,
                "kind": "target_owner_information",
                "index": 0
            }
        });
        assert_eq!(
            lower_choose_owner_library_position(
                &v6_ctx,
                lib_pos.as_object().unwrap(),
                &[],
                &mut derivs,
            )
            .expect("choose_owner_library_position must lower to ChooseOption in v6"),
            _np_rules_native::game::artifacts::instruction::Operation::ChooseOption {
                player: _np_rules_native::game::artifacts::instruction::RecipientRef::TargetOwner {
                    slot: 0,
                },
                target: Some(0),
                options: vec![
                    vec![
                        _np_rules_native::game::artifacts::instruction::Operation::MoveToOwnerLibrary {
                            target: 0,
                            position: _np_rules_native::game::state::LibraryPosition::Top,
                        },
                    ],
                    vec![
                        _np_rules_native::game::artifacts::instruction::Operation::MoveToOwnerLibrary {
                            target: 0,
                            position: _np_rules_native::game::state::LibraryPosition::Bottom,
                        },
                    ],
                ],
            }
        );

        let disc = json!({
            "op": "discover",
            "schema_version": 1,
            "player": "$controller",
            "amount": 4
        });
        assert_eq!(
            lower_discover(&v6_ctx, disc.as_object().unwrap(), &[], &mut derivs).unwrap(),
            Operation::Discover {
                amount: _np_rules_native::game::artifacts::quantity::AmountExpr::Fixed(4),
                tapped_treasure_difference: None,
            }
        );
        let disc_v2 = json!({
            "op": "discover",
            "schema_version": 2,
            "player": "$controller",
            "amount": 10
        });
        assert!(
            lower_discover(&v6_ctx, disc_v2.as_object().unwrap(), &[], &mut derivs)
                .unwrap_err()
                .message
                .contains("tapped_treasure_difference")
        );

        let curr_ctrl_mill = json!({
            "op": "mill",
            "player": "$target.current_controller.0",
            "count": 3
        });
        assert!(
            lower_mill(
                &v6_ctx,
                curr_ctrl_mill.as_object().unwrap(),
                &[],
                &mut derivs
            )
            .unwrap_err()
            .message
            .contains("TargetCurrentController0")
        );
    }

    #[test]
    fn wave3b_library_selection_variants_and_until_next_end_step() {
        let mut derivs = Vec::new();
        let (rec, prog) = make_ctx_data(
            "resolve",
            "stack",
            vec!["library.select.fixed_controller", "zone.impulse_access.fixed"],
            vec![],
        );
        let v6_base = LoweringContext::new(&rec, &prog, 6);
        let v6_ctx = v6_base
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        let v5_base = LoweringContext::new(&rec, &prog, 5);
        let v5_ctx = v5_base
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);

        // 1. TopAllMatchingToHandAndRest: Mulch (graveyard) & Goblin Ringleader (bottom)
        let mulch = json!({
            "op": "fixed_library_selection",
            "player": "$controller",
            "look_count": 4,
            "minimum": 0,
            "maximum": 4,
            "predicate_groups": [[{"types_any": ["land"], "zones": ["library"]}]],
            "selection_policy": "all_matching",
            "remainder_destination": "graveyard",
            "remainder_order": "chosen",
            "public_reveal": true,
            "selected_reveal": false
        });
        assert_eq!(
            lower_fixed_library_selection(&v6_ctx, mulch.as_object().unwrap(), &[], &mut derivs)
                .unwrap(),
            Operation::Library {
                instruction: LibraryInstruction::Selection {
                    selection: LibrarySelection::TopAllMatchingToHandAndRest {
                        look_count: 4,
                        predicate: ObjectPredicate {
                            zones: vec![Zone::Library],
                            types_any: vec![CardType::Land],
                            ..ObjectPredicate::default()
                        },
                        rest: LibraryRestDestination::Graveyard,
                        public_reveal: true,
                    },
                },
            }
        );
        // Reject unsupported selected_reveal: true and random_remainder: true on all_matching.
        let mut bad_all_reveal = mulch.clone();
        bad_all_reveal["selected_reveal"] = json!(true);
        assert!(
            lower_fixed_library_selection(
                &v6_ctx,
                bad_all_reveal.as_object().unwrap(),
                &[],
                &mut derivs,
            )
            .is_err()
        );
        let mut bad_all_random = mulch.clone();
        bad_all_random["remainder_destination"] = json!("library_bottom");
        bad_all_random["remainder_order"] = json!("random");
        assert!(
            lower_fixed_library_selection(
                &v6_ctx,
                bad_all_random.as_object().unwrap(),
                &[],
                &mut derivs,
            )
            .is_err()
        );

        // 2. TopOptionalSlotsToHandAndRest: Benefaction of Rhonas & Kaalia, Zenith Seeker
        let benefaction = json!({
            "op": "fixed_library_selection",
            "player": "$controller",
            "look_count": 5,
            "minimum": 0,
            "maximum": 2,
            "predicate_groups": [
                [{"types_any": ["creature"], "zones": ["library"]}],
                [{"types_any": ["enchantment"], "zones": ["library"]}]
            ],
            "selection_policy": "optional_slots",
            "remainder_destination": "graveyard",
            "remainder_order": "chosen",
            "public_reveal": true,
            "selected_reveal": false
        });
        assert!(matches!(
            lower_fixed_library_selection(
                &v6_ctx,
                benefaction.as_object().unwrap(),
                &[],
                &mut derivs,
            )
            .unwrap(),
            Operation::Library {
                instruction: LibraryInstruction::Selection {
                    selection: LibrarySelection::TopOptionalSlotsToHandAndRest {
                        look_count: 5,
                        rest: LibraryRestDestination::Graveyard,
                        random_remainder: false,
                        public_reveal: true,
                        selected_reveal: false,
                        ref slot_predicates,
                    },
                },
            } if slot_predicates.len() == 2
        ));
        let mut bad_slots = benefaction.clone();
        bad_slots["maximum"] = json!(3);
        assert!(
            lower_fixed_library_selection(
                &v6_ctx,
                bad_slots.as_object().unwrap(),
                &[],
                &mut derivs,
            )
            .is_err()
        );

        // 3. TopToHandAndTop: Telling Time & Diabolic Vision
        let telling_time = json!({
            "op": "fixed_library_selection",
            "player": "$controller",
            "look_count": 3,
            "minimum": 1,
            "maximum": 1,
            "predicate_groups": [],
            "selection_policy": "fixed_any",
            "remainder_destination": "library_top_then_bottom",
            "remainder_order": "chosen",
            "public_reveal": false,
            "selected_reveal": false
        });
        assert_eq!(
            lower_fixed_library_selection(
                &v6_ctx,
                telling_time.as_object().unwrap(),
                &[],
                &mut derivs,
            )
            .unwrap(),
            Operation::Library {
                instruction: LibraryInstruction::Selection {
                    selection: LibrarySelection::TopToHandAndTop {
                        look: 3,
                        take_hand: 1,
                        take_top: 1,
                        rest: LibraryRestDestination::Bottom,
                    },
                },
            }
        );
        let diabolic_vision = json!({
            "op": "fixed_library_selection",
            "player": "$controller",
            "look_count": 5,
            "minimum": 1,
            "maximum": 1,
            "predicate_groups": [],
            "selection_policy": "fixed_any",
            "remainder_destination": "library_top",
            "remainder_order": "chosen",
            "public_reveal": false,
            "selected_reveal": false
        });
        assert_eq!(
            lower_fixed_library_selection(
                &v6_ctx,
                diabolic_vision.as_object().unwrap(),
                &[],
                &mut derivs,
            )
            .unwrap(),
            Operation::Library {
                instruction: LibraryInstruction::Selection {
                    selection: LibrarySelection::TopToHandAndTop {
                        look: 5,
                        take_hand: 1,
                        take_top: 4,
                        rest: LibraryRestDestination::Bottom,
                    },
                },
            }
        );
        let mut bad_ttb = telling_time.clone();
        bad_ttb["look_count"] = json!(4);
        assert!(
            lower_fixed_library_selection(&v6_ctx, bad_ttb.as_object().unwrap(), &[], &mut derivs)
                .is_err()
        );

        // 4. TopOptionalGraveyard: Traveling Botanist (sv=15) & Gathering Stone (sv=6)
        let botanist = json!({
            "op": "fixed_library_selection",
            "player": "$controller",
            "look_count": 1,
            "minimum": 0,
            "maximum": 1,
            "predicate_groups": [[{"types_all": ["land"], "zones": ["library"]}]],
            "selection_policy": "up_to_matching",
            "remainder_destination": "optional_graveyard",
            "remainder_order": "chosen",
            "public_reveal": false,
            "selected_reveal": true,
            "schema_version": 15
        });
        assert_eq!(
            lower_fixed_library_selection(&v6_ctx, botanist.as_object().unwrap(), &[], &mut derivs)
                .unwrap(),
            Operation::Library {
                instruction: LibraryInstruction::Selection {
                    selection: LibrarySelection::TopOptionalGraveyard {
                        look_count: 1,
                        predicate: ObjectPredicate {
                            zones: vec![Zone::Library],
                            types_all: vec![CardType::Land],
                            ..ObjectPredicate::default()
                        },
                        selected_reveal: true,
                    },
                },
            }
        );
        let mut bad_opt_gy = botanist.clone();
        bad_opt_gy["public_reveal"] = json!(true);
        assert!(
            lower_fixed_library_selection(
                &v6_ctx,
                bad_opt_gy.as_object().unwrap(),
                &[],
                &mut derivs,
            )
            .is_err()
        );
        let mut bad_opt_gy_sv = botanist.clone();
        bad_opt_gy_sv["schema_version"] = json!(99);
        assert!(
            lower_fixed_library_selection(
                &v6_ctx,
                bad_opt_gy_sv.as_object().unwrap(),
                &[],
                &mut derivs,
            )
            .is_err()
        );

        // 5. ImpulseDuration::UntilNextEndStep rejected on v5, accepted on v6.
        let questing = json!({
            "op": "fixed_impulse_access",
            "player": "$controller",
            "count": 2,
            "duration": "until_next_end_step"
        });
        assert!(
            lower_fixed_impulse_access(&v5_ctx, questing.as_object().unwrap(), &[], &mut derivs)
                .is_err()
        );
        assert_eq!(
            lower_fixed_impulse_access(&v6_ctx, questing.as_object().unwrap(), &[], &mut derivs)
                .unwrap(),
            Operation::Library {
                instruction: LibraryInstruction::ExileTopAndPermit {
                    count: 2,
                    graveyard_free: false,
                    duration: ImpulseDuration::UntilNextEndStep,
                },
            }
        );
    }

    #[test]
    fn class_level_two_reveals_one_artifact_and_rejects_a_different_level() {
        let raw = json!({
            "op":"reveal_until_library_selection","schema_version":1,"player":"$controller",
            "predicate_groups":[[{"zones":["library"],"types_any":["artifact"]}]],
            "selection":"matching","stop_count":1,"selected_destination":"hand",
            "entry_tapped":false,"remainder_destination":"library_bottom","remainder_order":"random"
        });
        let (record, mut program) = make_ctx_data("permanent.class_level_changed.self",
            "battlefield", vec![], vec![raw.clone()]);
        program.abilities[0].capability_dependencies = [
            "library.select.fixed_controller","library.select.reveal_until_controller",
            "permanent.class.fixed_lifecycle","trigger.effect.fixed_event","trigger.placement.apnap",
        ].into_iter().map(str::to_owned).collect();
        let lower = |level| {
            let mut program = program.clone();
            program.abilities[0].event_condition = Some(json!({"field":"level","op":"eq","value":level}));
            let ctx = LoweringContext::new(&record, &program, 6)
                .for_ability(&program.abilities[0]).unwrap().for_instruction(0);
            lower_reveal_until(&ctx, raw.as_object().unwrap(), &[], &mut Vec::new())
        };
        assert!(matches!(lower(2), Ok(Operation::Library {
            instruction: LibraryInstruction::RevealUntil {
                selection: RevealUntilSelection::Matching, stop_count: 1,
                selected_destination: RevealUntilSelectedDestination::Hand,
                remainder_order: RemainderOrder::Random, ..
            }
        })));
        assert!(lower(3).is_err());
    }

    #[test]
    fn reveal_until_validates_positive_hand_and_battlefield_shapes() {
        let creature_hand = json!({
            "op": "reveal_until_library_selection",
            "schema_version": 1,
            "player": "$controller",
            "predicate_groups": [[{"types_any": ["creature"]}]],
            "selection": "matching",
            "stop_count": 1,
            "selected_destination": "hand",
            "entry_tapped": false,
            "remainder_destination": "library_bottom",
            "remainder_order": "random"
        });
        let (rec, prog) = make_ctx_data(
            "activate",
            "battlefield",
            vec![],
            vec![creature_hand.clone()],
        );
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        let mut derivs = Vec::new();

        let lowered = lower_reveal_until(&ctx, creature_hand.as_object().unwrap(), &[], &mut derivs)
            .expect("standard reveal_until creature->hand should lower");
        assert!(matches!(
            lowered,
            Operation::Library {
                instruction: LibraryInstruction::RevealUntil {
                    selection: RevealUntilSelection::Matching,
                    stop_count: 1,
                    selected_destination: RevealUntilSelectedDestination::Hand,
                    entry_tapped: false,
                    remainder_destination: LibraryRestDestination::Bottom,
                    remainder_order: RemainderOrder::Random,
                    ..
                }
            }
        ));

        let nonlegendary_bf = json!({
            "op": "reveal_until_library_selection",
            "schema_version": 1,
            "player": "$controller",
            "predicate_groups": [[{
                "zones": ["library"],
                "types_any": ["creature"],
                "excluded_supertypes": ["legendary"]
            }]],
            "selection": "matching",
            "stop_count": 1,
            "selected_destination": "battlefield",
            "entry_tapped": false,
            "remainder_destination": "library_bottom",
            "remainder_order": "random"
        });
        let lowered_bf =
            lower_reveal_until(&ctx, nonlegendary_bf.as_object().unwrap(), &[], &mut derivs)
                .expect("jalira nonlegendary creature->battlefield should lower");
        assert!(matches!(
            lowered_bf,
            Operation::Library {
                instruction: LibraryInstruction::RevealUntil {
                    selection: RevealUntilSelection::Matching,
                    stop_count: 1,
                    selected_destination: RevealUntilSelectedDestination::Battlefield,
                    entry_tapped: false,
                    remainder_destination: LibraryRestDestination::Bottom,
                    remainder_order: RemainderOrder::Random,
                    ..
                }
            }
        ));

        // Treasure Hunt: all_revealed nonland -> hand.
        let treasure_hunt = json!({
            "op": "reveal_until_library_selection",
            "schema_version": 1,
            "player": "$controller",
            "predicate_groups": [[{"zones": ["library"], "excluded_types": ["land"]}]],
            "selection": "all_revealed",
            "stop_count": 1,
            "selected_destination": "hand",
            "entry_tapped": false,
            "remainder_destination": "graveyard",
            "remainder_order": "chosen"
        });
        assert!(matches!(
            lower_reveal_until(&ctx, treasure_hunt.as_object().unwrap(), &[], &mut derivs).unwrap(),
            Operation::Library {
                instruction: LibraryInstruction::RevealUntil {
                    selection: RevealUntilSelection::AllRevealed,
                    selected_destination: RevealUntilSelectedDestination::Hand,
                    remainder_destination: LibraryRestDestination::Graveyard,
                    remainder_order: RemainderOrder::Chosen,
                    ..
                }
            }
        ));

        // Hermit Druid: basic land -> hand, rest -> graveyard.
        let hermit_druid = json!({
            "op": "reveal_until_library_selection",
            "schema_version": 1,
            "player": "$controller",
            "predicate_groups": [[{"zones": ["library"], "supertypes_all": ["basic"], "types_any": ["land"]}]],
            "selection": "matching",
            "stop_count": 1,
            "selected_destination": "hand",
            "entry_tapped": false,
            "remainder_destination": "graveyard",
            "remainder_order": "chosen"
        });
        assert!(matches!(
            lower_reveal_until(&ctx, hermit_druid.as_object().unwrap(), &[], &mut derivs).unwrap(),
            Operation::Library {
                instruction: LibraryInstruction::RevealUntil {
                    selection: RevealUntilSelection::Matching,
                    selected_destination: RevealUntilSelectedDestination::Hand,
                    remainder_destination: LibraryRestDestination::Graveyard,
                    remainder_order: RemainderOrder::Chosen,
                    ..
                }
            }
        ));
    }

    #[test]
    fn reveal_until_preserves_bottom_order_and_rejects_bad_remainder_or_tapped_hand() {
        let base_spec = json!({
            "op": "reveal_until_library_selection",
            "schema_version": 1,
            "player": "$controller",
            "predicate_groups": [[{"types_any": ["land"]}]],
            "selection": "matching",
            "stop_count": 1,
            "selected_destination": "hand",
            "entry_tapped": false,
            "remainder_destination": "library_bottom",
            "remainder_order": "chosen"
        });
        let (rec, prog) = make_ctx_data(
            "step.begin",
            "battlefield",
            vec![],
            vec![base_spec.clone()],
        );
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        let mut derivs = Vec::new();

        // Bottom-order preservation lowers `chosen` distinctly from `random`.
        let lowered = lower_reveal_until(&ctx, base_spec.as_object().unwrap(), &[], &mut derivs)
            .expect("chosen bottom-order reveal_until should lower");
        assert!(matches!(
            lowered,
            Operation::Library {
                instruction: LibraryInstruction::RevealUntil {
                    remainder_destination: LibraryRestDestination::Bottom,
                    remainder_order: RemainderOrder::Chosen,
                    ..
                }
            }
        ));

        // Hand destination cannot be entered tapped.
        let mut tapped_hand = base_spec.clone();
        tapped_hand["entry_tapped"] = json!(true);
        let err = lower_reveal_until(&ctx, tapped_hand.as_object().unwrap(), &[], &mut derivs)
            .unwrap_err()
            .message;
        assert!(err.contains("entry_tapped=true"), "unexpected error: {err}");

        // Unproved alternate remainder destination fails closed before RevealUntil stub.
        let mut bad_rem = base_spec;
        bad_rem["remainder_destination"] = json!("exile");
        let err = lower_reveal_until(&ctx, bad_rem.as_object().unwrap(), &[], &mut derivs)
            .unwrap_err()
            .message;
        assert!(
            err.contains("unsupported remainder_destination"),
            "unexpected error: {err}"
        );
    }

    #[test]
    fn reveal_until_announced_x_lowers_for_x_spell_and_rejects_non_spell() {
        let open_the_way = json!({
            "op": "reveal_until_library_selection",
            "schema_version": 3,
            "player": "$controller",
            "predicate_groups": [[{"zones": ["library"], "types_any": ["land"]}]],
            "selection": "matching",
            "stop_count": "$x",
            "selected_destination": "battlefield",
            "entry_tapped": true,
            "remainder_destination": "library_bottom",
            "remainder_order": "random"
        });
        let (mut rec, mut prog) = make_ctx_data(
            "resolve", "stack", vec!["library.select.player_capped_announced_land_reveal"],
            vec![open_the_way.clone()],
        );
        rec.mana_cost = Some("{X}{G}{G}".into());
        prog.faces[0].mana_cost = rec.mana_cost.clone();
        prog.abilities[0].provenance["template_id"] = json!("player-capped-reveal-until-lands-v3");
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base.for_ability(&prog.abilities[0]).unwrap().for_instruction(0);
        let mut derivs = Vec::new();
        let lowered = lower_reveal_until(&ctx, open_the_way.as_object().unwrap(), &[], &mut derivs)
            .expect("open the way reveal_until with $x should lower");
        assert!(matches!(
            lowered,
            Operation::Library {
                instruction: LibraryInstruction::RevealUntil {
                    stop_count: 1,
                    stop_count_expr: Some(AmountExpr::Captured(BoundAmountRef::AnnouncedX)),
                    selected_destination: RevealUntilSelectedDestination::Battlefield,
                    entry_tapped: true,
                    remainder_destination: LibraryRestDestination::Bottom,
                    remainder_order: RemainderOrder::Random,
                    ..
                }
            }
        ));

        for (field, invalid) in [
            ("schema_version", json!(1)),
            ("stop_count", json!(1)),
            ("entry_tapped", json!(false)),
            ("predicate_groups", json!([[{"zones":["library"],"types_any":["creature"]}]])),
        ] {
            let mut malformed = prog.clone();
            malformed.abilities[0].effects[0][field] = invalid;
            let ability = &malformed.abilities[0];
            let ctx = LoweringContext::new(&rec, &malformed, 6)
                .for_ability(ability).unwrap().for_instruction(0);
            assert!(lower_reveal_until(&ctx, ability.effects[0].as_object().unwrap(), &[], &mut derivs).is_err());
        }
        let mut uncapped = prog.clone();
        uncapped.abilities[0].capability_dependencies.clear();
        let uncapped_ctx = LoweringContext::new(&rec, &uncapped, 6)
            .for_ability(&uncapped.abilities[0]).unwrap().for_instruction(0);
        assert!(lower_reveal_until(&uncapped_ctx, open_the_way.as_object().unwrap(), &[], &mut derivs).is_err());
        let mut non_spell = prog.clone();
        non_spell.abilities[0].event = "activate".into();
        non_spell.abilities[0].active_zone = "battlefield".into();
        let non_spell_ctx = LoweringContext::new(&rec, &non_spell, 6)
            .for_ability(&non_spell.abilities[0]).unwrap().for_instruction(0);
        assert!(lower_reveal_until(&non_spell_ctx, open_the_way.as_object().unwrap(), &[], &mut derivs).is_err());

        // Keep the trusted template and capability but remove the printed X.
        let mut rec_no_x = rec.clone();
        rec_no_x.mana_cost = Some("{G}{G}".into());
        let mut prog_no_x = prog.clone();
        prog_no_x.faces[0].mana_cost = rec_no_x.mana_cost.clone();
        let base_no_x = LoweringContext::new(&rec_no_x, &prog_no_x, 6);
        let ctx_no_x = base_no_x
            .for_ability(&prog_no_x.abilities[0])
            .unwrap()
            .for_instruction(0);
        assert!(lower_reveal_until(&ctx_no_x, open_the_way.as_object().unwrap(), &[], &mut derivs).is_err());
    }

    #[test]
    fn reveal_until_rejects_empty_predicate_and_non_library_zone() {
        let base_spec = json!({
            "op": "reveal_until_library_selection",
            "schema_version": 1,
            "player": "$controller",
            "predicate_groups": [],
            "selection": "matching",
            "stop_count": 1,
            "selected_destination": "hand",
            "entry_tapped": false,
            "remainder_destination": "library_bottom",
            "remainder_order": "random"
        });
        let (rec, prog) = make_ctx_data(
            "creature.dies",
            "battlefield",
            vec![],
            vec![base_spec.clone()],
        );
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        let mut derivs = Vec::new();

        assert!(
            lower_reveal_until(&ctx, base_spec.as_object().unwrap(), &[], &mut derivs).is_err()
        );

        let mut empty_group = base_spec.clone();
        empty_group["predicate_groups"] = json!([[]]);
        assert!(
            lower_reveal_until(&ctx, empty_group.as_object().unwrap(), &[], &mut derivs).is_err()
        );

        let mut wrong_zone = base_spec;
        wrong_zone["predicate_groups"] = json!([[{
            "zones": ["graveyard"],
            "types_any": ["creature"]
        }]]);
        let err = lower_reveal_until(&ctx, wrong_zone.as_object().unwrap(), &[], &mut derivs)
            .unwrap_err()
            .message;
        assert!(err.contains("zone scope"), "unexpected error: {err}");
    }

    #[test]
    fn reveal_until_enforces_v6_gate_and_malformed_shapes() {
        let spec = json!({
            "op": "reveal_until_library_selection",
            "schema_version": 1,
            "player": "$controller",
            "predicate_groups": [[{"types_any": ["creature"]}]],
            "selection": "matching",
            "stop_count": 1,
            "selected_destination": "hand",
            "entry_tapped": false,
            "remainder_destination": "library_bottom",
            "remainder_order": "random"
        });
        let (rec, prog) = make_ctx_data("activate", "battlefield", vec![], vec![spec.clone()]);
        let v5_base = LoweringContext::new(&rec, &prog, 5);
        let v5_ctx = v5_base
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        let v6_base = LoweringContext::new(&rec, &prog, 6);
        let v6_ctx = v6_base
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        let mut derivs = Vec::new();

        // Pre-v6 schema is strictly rejected.
        let err = lower_reveal_until(&v5_ctx, spec.as_object().unwrap(), &[], &mut derivs)
            .unwrap_err()
            .message;
        assert!(err.contains("schema version 6+"), "unexpected error: {err}");

        // Malformed stop_count and non-controller player fail closed.
        let mut bad_stop = spec.clone();
        bad_stop["stop_count"] = json!(0);
        assert!(
            lower_reveal_until(&v6_ctx, bad_stop.as_object().unwrap(), &[], &mut derivs).is_err()
        );

        let mut bad_player = spec.clone();
        bad_player["player"] = json!("$opponent");
        assert!(
            lower_reveal_until(&v6_ctx, bad_player.as_object().unwrap(), &[], &mut derivs).is_err()
        );

        // Non-standard keyset variants still fail closed with their shape label.
        let bare = json!({
            "op": "reveal_until_library_selection",
            "schema_version": 1,
            "player": "$controller"
        });
        let err = lower_reveal_until(&v6_ctx, bare.as_object().unwrap(), &[], &mut derivs)
            .unwrap_err()
            .message;
        assert!(err.contains("`bare`"), "unexpected error: {err}");
    }

    #[test]
    fn reveal_until_dispatches_via_opcode_table_and_rejects_reflexive_sv2() {
        // Direct OPCODE_TABLE dispatch for Treasure Hunt (spell resolve/stack).
        let treasure_hunt = json!({
            "op": "reveal_until_library_selection",
            "schema_version": 1,
            "player": "$controller",
            "predicate_groups": [[{"zones": ["library"], "excluded_types": ["land"]}]],
            "selection": "all_revealed",
            "stop_count": 1,
            "selected_destination": "hand",
            "entry_tapped": false,
            "remainder_destination": "graveyard",
            "remainder_order": "chosen"
        });
        let (rec, prog) = make_ctx_data("resolve", "stack", vec![], vec![treasure_hunt.clone()]);
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base.for_ability(&prog.abilities[0]).unwrap().for_instruction(0);
        let lowered = crate::lowering::instructions::lower_instruction(&ctx, &treasure_hunt, &[])
            .expect("OPCODE_TABLE should dispatch reveal_until_library_selection");
        assert!(matches!(
            lowered,
            Operation::Library {
                instruction: LibraryInstruction::RevealUntil {
                    selection: RevealUntilSelection::AllRevealed,
                    stop_count: 1,
                    selected_destination: RevealUntilSelectedDestination::Hand,
                    remainder_destination: LibraryRestDestination::Graveyard,
                    remainder_order: RemainderOrder::Chosen,
                    ..
                }
            }
        ));

        // Yuna's Whistle (schema_version: 2 with reflexive trigger) must fail closed.
        let yunas_whistle = json!({
            "op": "reveal_until_library_selection",
            "schema_version": 2,
            "player": "$controller",
            "predicate_groups": [[{"zones": ["library"], "types_any": ["creature"]}]],
            "selection": "matching",
            "stop_count": 1,
            "selected_destination": "hand",
            "entry_tapped": false,
            "remainder_destination": "library_bottom",
            "remainder_order": "random"
        });
        let err = crate::lowering::instructions::lower_instruction(&ctx, &yunas_whistle, &[])
            .unwrap_err()
            .message;
        assert!(
            err.contains("schema_version=2"),
            "unexpected error for reflexive sv2: {err}"
        );

        // Time Lord Regeneration (multi-word subtype "time lord") dispatches cleanly.
        let time_lord = json!({
            "op": "reveal_until_library_selection",
            "schema_version": 1,
            "player": "$controller",
            "predicate_groups": [[{
                "colorless": null,
                "colors_all": [],
                "colors_any": [],
                "controller": null,
                "exclude_ref": null,
                "excluded_subtypes": [],
                "excluded_types": [],
                "include_phased_out": false,
                "keywords_all": [],
                "known_to_actor": null,
                "owner": null,
                "state_predicate": null,
                "subtypes_all": [],
                "subtypes_any": ["time lord"],
                "supertypes_all": [],
                "tapped": null,
                "token": null,
                "types_all": [],
                "types_any": ["creature"],
                "zones": ["library"]
            }]],
            "selection": "matching",
            "stop_count": 1,
            "selected_destination": "battlefield",
            "entry_tapped": false,
            "remainder_destination": "library_bottom",
            "remainder_order": "random"
        });
        let (tl_rec, tl_prog) = make_ctx_data("creature.dies.self", "battlefield", vec![], vec![time_lord.clone()]);
        let tl_base = LoweringContext::new(&tl_rec, &tl_prog, 6);
        let tl_ctx = tl_base.for_ability(&tl_prog.abilities[0]).unwrap().for_instruction(0);
        let tl_op = crate::lowering::instructions::lower_instruction(&tl_ctx, &time_lord, &[])
            .expect("Time Lord Regeneration reveal_until should dispatch");
        assert!(matches!(
            tl_op,
            Operation::Library {
                instruction: LibraryInstruction::RevealUntil {
                    selected_destination: RevealUntilSelectedDestination::Battlefield,
                    entry_tapped: false,
                    ..
                }
            }
        ));
    }

    #[test]
    fn reveal_until_lowers_inside_optional_payment_and_conditional_wrappers() {
        // Spinner of Souls: offer_optional_effect wrapping reveal_until_library_selection.
        let spinner = json!({
            "op": "offer_optional_effect",
            "player": "$controller",
            "effects": [{
                "op": "reveal_until_library_selection",
                "schema_version": 1,
                "player": "$controller",
                "predicate_groups": [[{"zones": ["library"], "types_any": ["creature"]}]],
                "selection": "matching",
                "stop_count": 1,
                "selected_destination": "hand",
                "entry_tapped": false,
                "remainder_destination": "library_bottom",
                "remainder_order": "random"
            }]
        });
        let (rec, prog) = make_ctx_data("creature.dies", "battlefield", vec![], vec![spinner.clone()]);
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base.for_ability(&prog.abilities[0]).unwrap().for_instruction(0);
        let sp_op = crate::lowering::instructions::lower_instruction(&ctx, &spinner, &[])
            .expect("Spinner of Souls wrapper should lower");
        assert!(matches!(
            sp_op,
            Operation::OptionalControlled { optional }
                if optional.has_closed_body()
                    && matches!(
                        optional.body.as_slice(),
                        [Operation::Library { instruction: LibraryInstruction::RevealUntil { .. } }]
                    )
        ));

        // Foster: offer_optional_mana_payment {1} wrapping reveal_until_library_selection.
        let foster = json!({
            "op": "offer_optional_mana_payment",
            "player": "$controller",
            "cost": {"B": 0, "C": 0, "G": 0, "GENERIC": 1, "R": 0, "U": 0, "W": 0},
            "effects": [{
                "op": "reveal_until_library_selection",
                "schema_version": 1,
                "player": "$controller",
                "predicate_groups": [[{"zones": ["library"], "types_any": ["creature"]}]],
                "selection": "matching",
                "stop_count": 1,
                "selected_destination": "hand",
                "entry_tapped": false,
                "remainder_destination": "graveyard",
                "remainder_order": "chosen"
            }]
        });
        let fo_op = crate::lowering::instructions::lower_instruction(&ctx, &foster, &[])
            .expect("Foster wrapper should lower");
        assert!(matches!(
            fo_op,
            Operation::OfferOptionalManaPayment { then_body, else_body, .. }
                if else_body.is_empty()
                    && matches!(
                        then_body.as_slice(),
                        [Operation::Library {
                            instruction: LibraryInstruction::RevealUntil {
                                remainder_destination: LibraryRestDestination::Graveyard,
                                ..
                            }
                        }]
                    )
        ));

        // Nissa, Resurgent Animist: apply_if_public_condition ordinal 2 wrapping Elf/Elemental group.
        let nissa = json!({
            "op": "apply_if_public_condition",
            "schema_version": 31,
            "player": "$controller",
            "resolution_ordinal": null,
            "mechanic_ids": ["reveal-until-library-selection"],
            "prefix_mechanic_ids": ["fixed-resolution-mana"],
            "condition": {"kind": "ability_resolution_ordinal", "ordinal": 2, "schema_version": 1},
            "effects": [{
                "op": "reveal_until_library_selection",
                "schema_version": 1,
                "player": "$controller",
                "predicate_groups": [[
                    {"zones": ["library"], "subtypes_any": ["elf"]},
                    {"zones": ["library"], "subtypes_any": ["elemental"]}
                ]],
                "selection": "matching",
                "stop_count": 1,
                "selected_destination": "hand",
                "entry_tapped": false,
                "remainder_destination": "library_bottom",
                "remainder_order": "random"
            }]
        });
        let mana = json!({
            "amount": 1, "op": "choose_mana", "player": "$controller", "schema_version": 2,
            "selection": "one_color", "source": "$source"
        });
        let (n_rec, mut n_prog) = make_ctx_data("land.enter", "battlefield", vec![], vec![mana, nissa.clone()]);
        let missing = LoweringContext::new(&n_rec, &n_prog, 6)
            .for_ability(&n_prog.abilities[0]).unwrap().for_instruction(1);
        assert!(crate::lowering::instructions::lower_instruction(&missing, &nissa, &[]).is_err());
        n_prog.abilities[0].coverage.push("current_ability_fragment_required".into());
        n_prog.abilities[0].event_condition = Some(json!({
            "field": "controller", "op": "eq", "value": "$source.controller"
        }));
        let n_base = LoweringContext::new(&n_rec, &n_prog, 6);
        let n_ctx = n_base.for_ability(&n_prog.abilities[0]).unwrap().for_instruction(1);
        let n_op = crate::lowering::instructions::lower_instruction(&n_ctx, &nissa, &[])
            .expect("Nissa, Resurgent Animist wrapper should lower");
        assert!(matches!(
            n_op,
            Operation::Conditional { then_body, else_body, .. }
                if else_body.is_empty()
                    && matches!(
                        then_body.as_slice(),
                        [Operation::Library {
                            instruction: LibraryInstruction::RevealUntil { predicate_groups, .. }
                        }] if predicate_groups.len() == 1 && predicate_groups[0].len() == 2
                    )
        ));
    }

    #[test]
    fn exile_top_library_card_lowers_plain_shapes_and_defers_play_until_next() {
        // Ingest shape: Ruination Guide & 7 other ingest creatures.
        let ingest = json!({
            "op": "exile_top_library_card",
            "player": "$context.target"
        });
        let (rec, prog) = make_ctx_data("activate", "battlefield", vec![], vec![ingest.clone()]);
        let v6_base = LoweringContext::new(&rec, &prog, 6);
        let v6_ctx = v6_base
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        let v5_base = LoweringContext::new(&rec, &prog, 5);
        let v5_ctx = v5_base
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        let mut derivs = Vec::new();
        assert_eq!(
            lower_exile_top(&v6_ctx, ingest.as_object().unwrap(), &[], &mut derivs).unwrap(),
            Operation::Library {
                instruction: LibraryInstruction::ExileTop {
                    count: 1,
                    player: MillPlayer::EventRecipient,
                    face_down: false,
                },
            }
        );

        // Controller shape: Precognition Field.
        let controller = json!({
            "op": "exile_top_library_card",
            "player": "$controller"
        });
        assert_eq!(
            lower_exile_top(&v6_ctx, controller.as_object().unwrap(), &[], &mut derivs).unwrap(),
            Operation::Library {
                instruction: LibraryInstruction::ExileTop {
                    count: 1,
                    player: MillPlayer::Controller,
                    face_down: false,
                },
            }
        );

        // Targeted player shape requires player target at slot 0.
        let targeted = json!({
            "op": "exile_top_library_card",
            "player": "$target.0"
        });
        assert_eq!(
            lower_exile_top(
                &v6_ctx,
                targeted.as_object().unwrap(),
                &[TargetRequirement::Player],
                &mut derivs
            )
            .unwrap(),
            Operation::Library {
                instruction: LibraryInstruction::ExileTop {
                    count: 1,
                    player: MillPlayer::Target { slot: 0 },
                    face_down: false,
                },
            }
        );
        assert!(lower_exile_top(&v6_ctx, targeted.as_object().unwrap(), &[], &mut derivs).is_err());

        // Schema v5 remains rejected.
        assert!(lower_exile_top(&v5_ctx, ingest.as_object().unwrap(), &[], &mut derivs).is_err());

        // Deferred shape: Unstable Amulet (play_until_next_exile_by_actor).
        let unstable = json!({
            "op": "exile_top_library_card",
            "player": "$controller",
            "play_until_next_exile_by_actor": 1
        });
        let err = lower_exile_top(&v6_ctx, unstable.as_object().unwrap(), &[], &mut derivs)
            .unwrap_err()
            .message;
        assert!(err.contains("play_until_next_exile"), "unexpected error: {err}");
    }

    #[test]
    fn exile_each_opponent_library_top_v2_keeps_the_printed_end_step_permission() {
        let oracle = "At the beginning of your end step, exile the top card of each opponent's library. You may play those cards for as long as they remain exiled. If you cast a spell this way, you may spend mana as though it were mana of any color to cast it.";
        let effect = json!({
            "op":"exile_each_opponent_library_top","controller":"$controller","schema_version":2,
        });
        let (record, mut program) = make_ctx_data(
            "step.begin",
            "battlefield",
            vec!["permission.exile.opponent_library_incarnation", "mana.spending.as_though"],
            vec![effect.clone()],
        );
        program.faces[0].oracle_text = format!("Flying
{oracle}");
        program.abilities[0].provenance["source_span"] = json!({"line":2});
        program.abilities[0].event_condition = Some(json!({"all":[
            {"field":"player","op":"eq","value":"$source.controller"},
            {"field":"step","op":"eq","value":"end_step"},
        ]}));
        let lower = |program: &crate::lowering::input::CardProgram, schema| {
            let ctx = LoweringContext::new(&record, program, schema)
                .for_ability(&program.abilities[0]).unwrap().for_instruction(0);
            lower_exile_each_opponent_library_top(&ctx, effect.as_object().unwrap(), &[], &mut vec![])
        };
        assert_eq!(lower(&program, 6).unwrap(), Operation::Library {
            instruction: LibraryInstruction::PlayOpponentsTopWhileExiled,
        });
        assert!(lower(&program, 5).is_err());

        let mut wrong_player = program.clone();
        wrong_player.abilities[0].event_condition.as_mut().unwrap()["all"][0]["value"] =
            json!("$context.player");
        assert!(lower(&wrong_player, 6).is_err());

        let mut wrong_printed_line = program.clone();
        wrong_printed_line.abilities[0].provenance["source_span"]["line"] = json!(1);
        assert!(lower(&wrong_printed_line, 6).is_err());

        program.abilities[0].capability_dependencies
            .retain(|capability| capability != "mana.spending.as_though");
        assert!(lower(&program, 6).is_err());
    }

    #[test]
    fn exile_each_opponent_library_top_lowers_v1_and_fails_closed_on_higher_versions() {
        let plain = json!({
            "op": "exile_each_opponent_library_top",
            "controller": "$controller",
            "schema_version": 1
        });
        let (rec, prog) = make_ctx_data("activate", "battlefield", vec![], vec![plain.clone()]);
        let v6_base = LoweringContext::new(&rec, &prog, 6);
        let v6_ctx = v6_base
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        let v5_base = LoweringContext::new(&rec, &prog, 5);
        let v5_ctx = v5_base
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        let mut derivs = Vec::new();
        assert_eq!(
            lower_exile_each_opponent_library_top(
                &v6_ctx,
                plain.as_object().unwrap(),
                &[],
                &mut derivs
            )
            .unwrap(),
            Operation::Library {
                instruction: LibraryInstruction::ExileTop {
                    count: 1,
                    player: MillPlayer::Opponents,
                    face_down: false,
                },
            }
        );

        assert!(
            lower_exile_each_opponent_library_top(
                &v5_ctx,
                plain.as_object().unwrap(),
                &[],
                &mut derivs
            )
            .is_err()
        );

        for higher in [
            json!({
                "op": "exile_each_opponent_library_top",
                "controller": "$controller",
                "schema_version": 2
            }),
            json!({
                "op": "exile_each_opponent_library_top",
                "controller": "$controller",
                "library_owner": "$context.target",
                "schema_version": 5
            }),
            json!({
                "op": "exile_each_opponent_library_top",
                "controller": "$controller",
                "position": "bottom",
                "cast": "permanent_spell",
                "schema_version": 8
            }),
        ] {
            let err = lower_exile_each_opponent_library_top(
                &v6_ctx,
                higher.as_object().unwrap(),
                &[],
                &mut derivs,
            )
            .unwrap_err()
            .message;
            if higher["schema_version"] == 2 {
                assert_eq!(err, "each opponent top-card permission differs from its closed end-step source");
            } else {
                assert!(err.contains("is unrepresented"), "unexpected error: {err}");
            }
        }

        let bad_controller = json!({
            "op": "exile_each_opponent_library_top",
            "controller": "$target.0",
            "schema_version": 1
        });
        assert!(
            lower_exile_each_opponent_library_top(
                &v6_ctx,
                bad_controller.as_object().unwrap(),
                &[],
                &mut derivs
            )
            .is_err()
        );

        let extra_field = json!({
            "op": "exile_each_opponent_library_top",
            "controller": "$controller",
            "schema_version": 1,
            "face_down": true
        });
        assert!(
            lower_exile_each_opponent_library_top(
                &v6_ctx,
                extra_field.as_object().unwrap(),
                &[],
                &mut derivs
            )
            .is_err()
        );
    }
}
