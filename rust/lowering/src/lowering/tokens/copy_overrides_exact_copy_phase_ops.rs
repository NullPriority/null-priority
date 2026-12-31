//! Verbatim split of temporary/occurrence copy lowering (`copy_until_end_of_turn`,
//! `choose_temporary_copy_subject`, `offer_temporary_occurrence_copy`) from
//! `w9_exact_copy_phase_ops.rs`.

use serde_json::{Map, Value};

use _np_rules_native::game::artifacts::TokenDefinition;
use _np_rules_native::game::artifacts::action_targets::TargetRequirement;
use _np_rules_native::game::artifacts::instruction::{
    Operation, TemporaryCopyScope, TokenCopyException,
};
use _np_rules_native::game::layers::Duration;

use crate::lowering::context::{
    LoweringContext, LoweringResult, err, require_exact_fields_labeled as require_exact_keys,
    require_v6, str_field,
};
use crate::lowering::tokens::copy_overrides::parse_copy_exception_v6;

const COPY_UNTIL_END_OF_TURN_FAMILY_KEYS: &[&str] = &[
    "temporary_creature_copy_set_version",
    "temporary_self_copy_version",
    "controlled_artifact_copy_version",
    "temp_self_copy_exception_version",
    "persistent_public_copy_version",
    "announced_artifact_copy_version",
    "graveyard_exile_copy_version",
    "linked_exile_copy_version",
    "land_self_copy_version",
    "linked_entry_vehicle_copy",
    "announced_graveyard_copy_version",
    "first_main_named_copy_version",
    "persistent_self_copy_trigger_version",
    "retained_color_upkeep_copy_version",
];

pub(crate) fn has_copy_until_end_of_turn_family_key(map: &Map<String, Value>) -> bool {
    COPY_UNTIL_END_OF_TURN_FAMILY_KEYS
        .iter()
        .any(|key| map.contains_key(*key))
}

fn bool_field(map: &Map<String, Value>, key: &str) -> Option<bool> {
    map.get(key).and_then(Value::as_bool)
}

fn u64_field(map: &Map<String, Value>, key: &str) -> Option<u64> {
    map.get(key).and_then(Value::as_u64)
}

fn require_target_slot(
    targets: &[TargetRequirement],
    index: usize,
    label: &str,
) -> LoweringResult<()> {
    if index >= targets.len() {
        return Err(err(format!(
            "{label} references `$target.{index}` but only {} target(s) declared",
            targets.len()
        )));
    }
    Ok(())
}

fn validate_copy_exception_object(val: &Value, label: &str) -> LoweringResult<()> {
    let obj = val
        .as_object()
        .ok_or_else(|| err(format!("{label} must be a JSON object")))?;
    let sv = u64_field(obj, "schema_version")
        .ok_or_else(|| err(format!("{label} missing integer `schema_version`")))?;
    match sv {
        1 => require_exact_keys(
            obj,
            &[
                "schema_version",
                "add_ability_fragments",
                "add_card_types",
                "add_keywords",
                "add_subtypes",
                "colors",
                "creature_subtypes",
                "power",
                "remove_legendary",
                "toughness",
            ],
            label,
        )?,
        9 => require_exact_keys(
            obj,
            &[
                "schema_version",
                "add_ability_fragments",
                "add_card_types",
                "add_keywords",
                "add_subtypes",
                "add_supertypes",
                "colors",
                "creature_subtypes",
                "name",
                "power",
                "remove_legendary",
                "toughness",
            ],
            label,
        )?,
        other => {
            return Err(err(format!(
                "{label} has unsupported `schema_version`: {other}"
            )));
        }
    }
    if bool_field(obj, "remove_legendary").is_none() {
        return Err(err(format!("{label} `remove_legendary` must be a boolean")));
    }
    for arr_key in [
        "add_ability_fragments",
        "add_card_types",
        "add_keywords",
        "add_subtypes",
    ] {
        if !obj.get(arr_key).is_some_and(Value::is_array) {
            return Err(err(format!("{label} `{arr_key}` must be an array")));
        }
    }
    if sv == 9 {
        if !obj.get("add_supertypes").is_some_and(Value::is_array) {
            return Err(err(format!("{label} `add_supertypes` must be an array")));
        }
        if let Some(name) = obj.get("name") {
            if !(name.is_null() || name.as_str().is_some_and(|s| !s.is_empty())) {
                return Err(err(format!(
                    "{label} `name` must be null or a non-empty string"
                )));
            }
        }
    }
    Ok(())
}

fn parse_temporary_copy_exception(
    val: &Value,
    label: &str,
) -> LoweringResult<Option<TokenCopyException>> {
    validate_copy_exception_object(val, label)?;
    let obj = val
        .as_object()
        .ok_or_else(|| err(format!("{label} must be a JSON object")))?;
    let sv = u64_field(obj, "schema_version")
        .ok_or_else(|| err(format!("{label} missing integer `schema_version`")))?;
    if sv == 9 {
        let supertypes = obj
            .get("add_supertypes")
            .and_then(Value::as_array)
            .ok_or_else(|| err(format!("{label} `add_supertypes` must be an array")))?;
        if !supertypes.is_empty() {
            return Err(err(format!(
                "{label} `add_supertypes` is not representable on TokenCopyException ({supertypes:?})"
            )));
        }
        let mut normalized = obj.clone();
        normalized.remove("add_supertypes");
        normalized.insert("schema_version".to_owned(), Value::from(1u64));
        return parse_copy_exception_v6(&Value::Object(normalized));
    }
    parse_copy_exception_v6(val)
}

fn finish_eot_copy_op(
    scope: TemporaryCopyScope,
    targets: &[TargetRequirement],
) -> LoweringResult<Operation> {
    scope.validate().map_err(|e| err(e.to_string()))?;
    for slot in scope.target_slots() {
        require_target_slot(targets, slot, "copy_until_end_of_turn")?;
    }
    let op = Operation::CopyUntilEndOfTurn {
        scope,
        duration: Duration::UntilEndOfTurn,
    };
    op.validate().map_err(|e| err(e.to_string()))?;
    Ok(op)
}

/// Lowers admitted EOT `copy_until_end_of_turn` corpus families (46 corpus rows)
/// into [`Operation::CopyUntilEndOfTurn`], and keeps non-EOT / unsupported
/// model or exception families strictly fail-closed.
pub(crate) fn lower_copy_until_end_of_turn(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    require_v6(ctx, "copy_until_end_of_turn")?;
    if str_field(map, "op") != Some("copy_until_end_of_turn") {
        return Err(err(
            "copy_until_end_of_turn requires `op: \"copy_until_end_of_turn\"`",
        ));
    }
    let label = "copy_until_end_of_turn";

    let spec = if map.contains_key("temporary_creature_copy_set_version") {
        require_exact_keys(
            map,
            &[
                "op",
                "scope",
                "target",
                "temporary_creature_copy_set_version",
            ],
            label,
        )?;
        require_target_slot(targets, 0, label)?;
        if str_field(map, "target") != Some("$target.0") {
            return Err(err("copy_until_end_of_turn `target` must be `$target.0`"));
        }
        let ver = u64_field(map, "temporary_creature_copy_set_version").unwrap_or(0);
        let scope = str_field(map, "scope").unwrap_or("");
        let scope = match (ver, scope) {
            (1, "other_controlled_creatures_nonlegendary") => {
                TemporaryCopyScope::OtherControlledCreaturesNonlegendary { model: 0 }
            }
            (1, "all_other_creatures") => TemporaryCopyScope::AllOtherCreatures { model: 0 },
            (2, "all_other_creatures_nonlegendary") => {
                TemporaryCopyScope::AllOtherCreaturesNonlegendary { model: 0 }
            }
            (3, "other_controlled_artifacts") => {
                TemporaryCopyScope::OtherControlledArtifacts { model: 0 }
            }
            _ => {
                return Err(err(format!(
                    "copy_until_end_of_turn invalid set copy (scope={scope:?}, version={ver})"
                )));
            }
        };
        return finish_eot_copy_op(scope, targets);
    } else if map.contains_key("temporary_self_copy_version") {
        let ver = u64_field(map, "temporary_self_copy_version").unwrap_or(0);
        match ver {
            1 | 3 => {
                require_exact_keys(
                    map,
                    &["op", "source", "target", "temporary_self_copy_version"],
                    label,
                )?;
            }
            2 | 4 | 5 => {
                require_exact_keys(
                    map,
                    &[
                        "op",
                        "source",
                        "target",
                        "copy_exception",
                        "temporary_self_copy_version",
                    ],
                    label,
                )?;
            }
            _ => {
                return Err(err(format!(
                    "copy_until_end_of_turn unsupported `temporary_self_copy_version`: {ver}"
                )));
            }
        }
        require_target_slot(targets, 0, label)?;
        if str_field(map, "source") != Some("$source.zone_object")
            || str_field(map, "target") != Some("$target.0")
        {
            return Err(err(
                "copy_until_end_of_turn self-copy requires source=`$source.zone_object` and target=`$target.0`",
            ));
        }
        let copy_exception = if let Some(exc) = map.get("copy_exception") {
            parse_temporary_copy_exception(exc, "copy_until_end_of_turn.copy_exception")?
        } else {
            None
        };
        let scope = if ver == 3 {
            TemporaryCopyScope::SourceFromGraveyardTarget {
                model: 0,
                copy_exception,
            }
        } else {
            TemporaryCopyScope::SourceFromTarget {
                model: 0,
                copy_exception,
            }
        };
        return finish_eot_copy_op(scope, targets);
    } else if map.contains_key("controlled_artifact_copy_version") {
        require_exact_keys(
            map,
            &[
                "op",
                "model",
                "recipient",
                "controlled_artifact_copy_version",
            ],
            label,
        )?;
        require_target_slot(targets, 0, label)?;
        require_target_slot(targets, 1, label)?;
        if str_field(map, "recipient") != Some("$target.0")
            || str_field(map, "model") != Some("$target.1")
        {
            return Err(err(
                "copy_until_end_of_turn controlled_artifact_copy requires recipient=`$target.0`, model=`$target.1`",
            ));
        }
        let ver = u64_field(map, "controlled_artifact_copy_version").unwrap_or(0);
        if !matches!(ver, 1 | 2) {
            return Err(err(format!(
                "copy_until_end_of_turn unsupported `controlled_artifact_copy_version`: {ver}"
            )));
        }
        return finish_eot_copy_op(
            TemporaryCopyScope::TargetFromTarget {
                receiver: 0,
                model: 1,
            },
            targets,
        );
    } else if map.contains_key("persistent_public_copy_version") {
        require_exact_keys(
            map,
            &["op", "model", "recipient", "persistent_public_copy_version"],
            label,
        )?;
        require_target_slot(targets, 0, label)?;
        require_target_slot(targets, 1, label)?;
        if str_field(map, "recipient") != Some("$target.0")
            || str_field(map, "model") != Some("$target.1")
            || u64_field(map, "persistent_public_copy_version") != Some(1)
        {
            return Err(err(
                "copy_until_end_of_turn invalid persistent_public_copy_version shape",
            ));
        }
        "Operation::CopyUntilEndOfTurn { receiver: Target(0), model: Target(1), duration: Permanent, exception: None }".to_string()
    } else if map.contains_key("announced_artifact_copy_version") {
        require_exact_keys(
            map,
            &["op", "source", "target", "announced_artifact_copy_version"],
            label,
        )?;
        require_target_slot(targets, 0, label)?;
        if str_field(map, "source") != Some("$source.zone_object")
            || str_field(map, "target") != Some("$target.0")
            || u64_field(map, "announced_artifact_copy_version") != Some(1)
        {
            return Err(err(
                "copy_until_end_of_turn invalid announced_artifact_copy shape",
            ));
        }
        "Operation::CopyUntilEndOfTurn { receiver: Source, model: Target(0), duration: Permanent, exception: None }".to_string()
    } else if map.contains_key("graveyard_exile_copy_version") {
        require_exact_keys(
            map,
            &["op", "source", "target", "graveyard_exile_copy_version"],
            label,
        )?;
        require_target_slot(targets, 0, label)?;
        if str_field(map, "source") != Some("$source.zone_object")
            || str_field(map, "target") != Some("$target.0")
            || u64_field(map, "graveyard_exile_copy_version") != Some(1)
        {
            return Err(err(
                "copy_until_end_of_turn invalid graveyard_exile_copy shape",
            ));
        }
        "Operation::CopyUntilEndOfTurn { receiver: Source, model: ExiledTarget(0), duration: Permanent, exception: None }".to_string()
    } else if map.contains_key("linked_exile_copy_version") {
        require_exact_keys(
            map,
            &[
                "op",
                "source",
                "target",
                "ability_pair",
                "linked_exile_copy_version",
            ],
            label,
        )?;
        require_target_slot(targets, 0, label)?;
        if str_field(map, "source") != Some("$source.zone_object")
            || str_field(map, "target") != Some("$target.0")
            || u64_field(map, "linked_exile_copy_version") != Some(1)
        {
            return Err(err(
                "copy_until_end_of_turn invalid linked_exile_copy shape",
            ));
        }
        let pair = str_field(map, "ability_pair")
            .filter(|s| !s.is_empty())
            .ok_or_else(|| err("copy_until_end_of_turn `ability_pair` must be non-empty string"))?;
        format!(
            "Operation::CopyUntilEndOfTurn {{ receiver: Source, model: LinkedExile({pair:?}), duration: Permanent, exception: None }}"
        )
    } else if map.contains_key("land_self_copy_version") {
        require_exact_keys(
            map,
            &["op", "source", "target", "land_self_copy_version"],
            label,
        )?;
        require_target_slot(targets, 0, label)?;
        if str_field(map, "source") != Some("$source.zone_object")
            || str_field(map, "target") != Some("$target.0")
            || u64_field(map, "land_self_copy_version") != Some(1)
        {
            return Err(err("copy_until_end_of_turn invalid land_self_copy shape"));
        }
        "Operation::CopyUntilEndOfTurn { receiver: Source, model: Target(0), duration: Permanent, exception: Some(RetainSelfCopyAbility) }".to_string()
    } else if map.contains_key("linked_entry_vehicle_copy") {
        require_exact_keys(map, &["op", "source", "linked_entry_vehicle_copy"], label)?;
        if str_field(map, "source") != Some("$source.zone_object")
            || u64_field(map, "linked_entry_vehicle_copy") != Some(1)
        {
            return Err(err(
                "copy_until_end_of_turn invalid linked_entry_vehicle_copy shape",
            ));
        }
        "Operation::CopyUntilEndOfTurn { receiver: Source, model: LinkedEntryExile, duration: EndOfTurn, exception: Some(VehicleArtifact) }".to_string()
    } else if map.contains_key("announced_graveyard_copy_version") {
        let ver = u64_field(map, "announced_graveyard_copy_version").unwrap_or(0);
        let exc_spec = match ver {
            1 => {
                require_exact_keys(
                    map,
                    &[
                        "op",
                        "source",
                        "target",
                        "retained_name",
                        "announced_graveyard_copy_version",
                    ],
                    label,
                )?;
                if str_field(map, "retained_name").unwrap_or("").is_empty() {
                    return Err(err(
                        "copy_until_end_of_turn `retained_name` must be a non-empty string",
                    ));
                }
                "Some(RetainedName)"
            }
            2 => {
                require_exact_keys(
                    map,
                    &["op", "source", "target", "announced_graveyard_copy_version"],
                    label,
                )?;
                "None"
            }
            _ => {
                return Err(err(format!(
                    "copy_until_end_of_turn unsupported `announced_graveyard_copy_version`: {ver}"
                )));
            }
        };
        require_target_slot(targets, 0, label)?;
        if str_field(map, "source") != Some("$source.zone_object")
            || str_field(map, "target") != Some("$target.0")
        {
            return Err(err(
                "copy_until_end_of_turn invalid announced_graveyard_copy binding",
            ));
        }
        format!(
            "Operation::CopyUntilEndOfTurn {{ receiver: Source, model: GraveyardTarget(0), duration: Permanent, exception: {exc_spec} }}"
        )
    } else if map.contains_key("first_main_named_copy_version") {
        require_exact_keys(
            map,
            &[
                "op",
                "source",
                "target",
                "name",
                "first_main_named_copy_version",
            ],
            label,
        )?;
        require_target_slot(targets, 0, label)?;
        if str_field(map, "source") != Some("$source.zone_object")
            || str_field(map, "target") != Some("$target.0")
            || u64_field(map, "first_main_named_copy_version") != Some(1)
            || str_field(map, "name").unwrap_or("").is_empty()
        {
            return Err(err(
                "copy_until_end_of_turn invalid first_main_named_copy shape",
            ));
        }
        "Operation::CopyUntilEndOfTurn { receiver: Source, model: Target(0), duration: Permanent, exception: Some(RetainName) }".to_string()
    } else if map.contains_key("persistent_self_copy_trigger_version") {
        let ver = u64_field(map, "persistent_self_copy_trigger_version").unwrap_or(0);
        let exc_spec = match ver {
            1 => {
                require_exact_keys(
                    map,
                    &[
                        "op",
                        "source",
                        "target",
                        "persistent_self_copy_trigger_version",
                    ],
                    label,
                )?;
                "RetainTrigger"
            }
            2 => {
                require_exact_keys(
                    map,
                    &[
                        "op",
                        "source",
                        "target",
                        "name",
                        "persistent_self_copy_trigger_version",
                    ],
                    label,
                )?;
                if str_field(map, "name").unwrap_or("").is_empty() {
                    return Err(err(
                        "copy_until_end_of_turn persistent_self_copy_trigger v2 `name` must be non-empty",
                    ));
                }
                "RetainTriggerAndName"
            }
            _ => {
                return Err(err(format!(
                    "copy_until_end_of_turn unsupported `persistent_self_copy_trigger_version`: {ver}"
                )));
            }
        };
        require_target_slot(targets, 0, label)?;
        if str_field(map, "source") != Some("$source.zone_object")
            || str_field(map, "target") != Some("$target.0")
        {
            return Err(err(
                "copy_until_end_of_turn invalid persistent_self_copy_trigger binding",
            ));
        }
        format!(
            "Operation::CopyUntilEndOfTurn {{ receiver: Source, model: Target(0), duration: Permanent, exception: Some({exc_spec}) }}"
        )
    } else if map.contains_key("retained_color_upkeep_copy_version") {
        require_exact_keys(
            map,
            &[
                "op",
                "source",
                "target",
                "retained_color_upkeep_copy_version",
            ],
            label,
        )?;
        require_target_slot(targets, 0, label)?;
        if str_field(map, "source") != Some("$source.zone_object")
            || str_field(map, "target") != Some("$target.0")
            || u64_field(map, "retained_color_upkeep_copy_version") != Some(1)
        {
            return Err(err(
                "copy_until_end_of_turn invalid retained_color_upkeep_copy shape",
            ));
        }
        "Operation::CopyUntilEndOfTurn { receiver: Source, model: Target(0), duration: Permanent, exception: Some(RetainColorAndUpkeepTrigger) }".to_string()
    } else if map.contains_key("temp_self_copy_exception_version") {
        require_exact_keys(
            map,
            &[
                "op",
                "source",
                "target",
                "copy_exception",
                "temp_self_copy_exception_version",
            ],
            label,
        )?;
        require_target_slot(targets, 0, label)?;
        if str_field(map, "source") != Some("$source.zone_object")
            || str_field(map, "target") != Some("$target.0")
            || u64_field(map, "temp_self_copy_exception_version") != Some(1)
        {
            return Err(err(
                "copy_until_end_of_turn invalid temp_self_copy_exception shape",
            ));
        }
        let copy_exception = parse_temporary_copy_exception(
            map.get("copy_exception").unwrap(),
            "copy_until_end_of_turn.copy_exception",
        )?;
        return finish_eot_copy_op(
            TemporaryCopyScope::SourceFromTarget {
                model: 0,
                copy_exception,
            },
            targets,
        );
    } else {
        return Err(err(
            "copy_until_end_of_turn missing recognized closed copy family version key",
        ));
    };

    Err(err(format!(
        "copy_until_end_of_turn missing artifact variant: {spec}"
    )))
}

/// Closed validator + fail-closed handler for `choose_temporary_copy_subject` (6 corpus rows).
///
/// Validated shapes:
/// - `scope: "nonlegendary_for_one_target"` with `receivers: ["$target.0"]`, `schema_version: 1` (2).
/// - `scope: "creature_for_controlled_targets"` with `receivers: "$targets"`, `schema_version: 1` (2).
/// - `linked_clue_copy_version: 1` with `ability_pair: "$context.linked_clue_copy_pair"` (2).
pub(crate) fn lower_choose_temporary_copy_subject(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    require_v6(ctx, "choose_temporary_copy_subject")?;
    let label = "choose_temporary_copy_subject";

    if str_field(map, "player") != Some("$controller") {
        return Err(err(
            "choose_temporary_copy_subject requires `player: \"$controller\"`",
        ));
    }

    let spec = if map.contains_key("linked_clue_copy_version") {
        require_exact_keys(
            map,
            &["op", "player", "ability_pair", "linked_clue_copy_version"],
            label,
        )?;
        if u64_field(map, "linked_clue_copy_version") != Some(1)
            || str_field(map, "ability_pair") != Some("$context.linked_clue_copy_pair")
        {
            return Err(err(
                "choose_temporary_copy_subject invalid `linked_clue_copy_version` shape",
            ));
        }
        "Operation::ChooseTemporaryCopySubject { chooser: Controller, scope: LinkedClueCopyPair }"
    } else {
        require_exact_keys(
            map,
            &["op", "player", "receivers", "schema_version", "scope"],
            label,
        )?;
        if u64_field(map, "schema_version") != Some(1) {
            return Err(err(
                "choose_temporary_copy_subject requires `schema_version: 1`",
            ));
        }
        let scope = str_field(map, "scope")
            .ok_or_else(|| err("choose_temporary_copy_subject missing `scope`"))?;
        match scope {
            "nonlegendary_for_one_target" => {
                require_target_slot(targets, 0, label)?;
                let is_single_t0 = map
                    .get("receivers")
                    .and_then(Value::as_array)
                    .map(|a| a.len() == 1 && a[0].as_str() == Some("$target.0"))
                    .unwrap_or(false);
                if !is_single_t0 {
                    return Err(err(
                        "choose_temporary_copy_subject `nonlegendary_for_one_target` requires receivers=[\"$target.0\"]",
                    ));
                }
                "Operation::ChooseTemporaryCopySubject { chooser: Controller, scope: NonlegendaryForOneTarget(0) }"
            }
            "creature_for_controlled_targets" => {
                if str_field(map, "receivers") != Some("$targets") {
                    return Err(err(
                        "choose_temporary_copy_subject `creature_for_controlled_targets` requires receivers=\"$targets\"",
                    ));
                }
                "Operation::ChooseTemporaryCopySubject { chooser: Controller, scope: CreatureForControlledTargets }"
            }
            other => {
                return Err(err(format!(
                    "choose_temporary_copy_subject unsupported `scope`: `{other}`"
                )));
            }
        }
    };

    Err(err(format!(
        "choose_temporary_copy_subject missing artifact variant: {spec}"
    )))
}

/// Closed validator + fail-closed handler for `offer_temporary_occurrence_copy` (4 corpus rows).
///
/// Validated shapes:
/// - `schema_version: 1`: `op, player, receiver, schema_version, copy_spec` (2).
/// - `schema_version: 2`: `op, player, receiver, schema_version, copy_spec, copy_exception` (2).
pub(crate) fn lower_offer_temporary_occurrence_copy(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    _targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    require_v6(ctx, "offer_temporary_occurrence_copy")?;
    let label = "offer_temporary_occurrence_copy";

    let sv = u64_field(map, "schema_version")
        .ok_or_else(|| err("offer_temporary_occurrence_copy missing `schema_version`"))?;
    match sv {
        1 => require_exact_keys(
            map,
            &["op", "player", "receiver", "schema_version", "copy_spec"],
            label,
        )?,
        2 => require_exact_keys(
            map,
            &[
                "op",
                "player",
                "receiver",
                "schema_version",
                "copy_spec",
                "copy_exception",
            ],
            label,
        )?,
        other => {
            return Err(err(format!(
                "offer_temporary_occurrence_copy unsupported `schema_version`: {other}"
            )));
        }
    }

    if str_field(map, "player") != Some("$controller")
        || str_field(map, "receiver") != Some("$source.zone_object")
    {
        return Err(err(
            "offer_temporary_occurrence_copy requires player=\"$controller\" and receiver=\"$source.zone_object\"",
        ));
    }

    let copy_spec = map
        .get("copy_spec")
        .and_then(Value::as_object)
        .ok_or_else(|| err("offer_temporary_occurrence_copy `copy_spec` must be an object"))?;
    require_exact_keys(
        copy_spec,
        &[
            "cleanup",
            "exception",
            "keyword_duration",
            "origin",
            "schema_version",
            "temporary_keywords",
        ],
        "offer_temporary_occurrence_copy.copy_spec",
    )?;
    if u64_field(copy_spec, "schema_version") != Some(1)
        || str_field(copy_spec, "origin") != Some("event_object")
        || str_field(copy_spec, "cleanup") != Some("none")
        || str_field(copy_spec, "keyword_duration") != Some("zone_object")
    {
        return Err(err(
            "offer_temporary_occurrence_copy.copy_spec does not match closed v1 schema",
        ));
    }
    if !copy_spec
        .get("temporary_keywords")
        .and_then(Value::as_array)
        .is_some_and(|arr| arr.iter().all(Value::is_string))
    {
        return Err(err(
            "offer_temporary_occurrence_copy.copy_spec `temporary_keywords` must be an array of strings",
        ));
    }
    validate_copy_exception_object(
        copy_spec.get("exception").unwrap(),
        "offer_temporary_occurrence_copy.copy_spec.exception",
    )?;
    if let Some(exc) = map.get("copy_exception") {
        validate_copy_exception_object(exc, "offer_temporary_occurrence_copy.copy_exception")?;
    }

    Err(err(format!(
        "offer_temporary_occurrence_copy missing artifact variant: Operation::OfferTemporaryOccurrenceCopy {{ chooser: Controller, receiver: Source, origin: EventObject, has_exception: {} }}",
        sv == 2
    )))
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::lowering::input::{AbilityIR, CardProgram, CardRecord, FaceIR};
    use crate::lowering::transform_layouts::transform::lower_flip_source_permanent;
    use serde_json::json;

    fn as_map(value: &Value) -> &Map<String, Value> {
        value.as_object().expect("expected JSON object")
    }

    fn make_ctx_data(event: &str, active_zone: &str, effect: Value) -> (CardRecord, CardProgram) {
        let face = FaceIR {
            face_id: "front".to_string(),
            name: "Test Card".to_string(),
            ..Default::default()
        };
        let record = CardRecord {
            oracle_id: "00000000-0000-0000-0000-000000000001".to_string(),
            name: "Test Card".to_string(),
            layout: "normal".to_string(),
            ..Default::default()
        };
        let ability = AbilityIR {
            key: "a0".to_string(),
            ability_id: "a0".to_string(),
            face_id: Some("front".to_string()),
            event: event.to_string(),
            active_zone: active_zone.to_string(),
            effects: vec![effect],
            ..Default::default()
        };
        let program = CardProgram {
            oracle_id: record.oracle_id.clone(),
            faces: vec![face],
            abilities: vec![ability],
            ..Default::default()
        };
        (record, program)
    }

    fn assert_missing_variant(res: LoweringResult<Operation>, expected_substr: &str) {
        let msg = res.expect_err("expected fail-closed error").message;
        assert!(
            msg.contains("missing artifact variant") && msg.contains(expected_substr),
            "expected missing artifact variant containing `{expected_substr}`, got `{msg}`"
        );
    }

    #[test]
    fn copy_until_end_of_turn_validates_families_and_rejects_bad_keys() {
        let sample_set = json!({
            "op": "copy_until_end_of_turn",
            "scope": "all_other_creatures",
            "target": "$target.0",
            "temporary_creature_copy_set_version": 1
        });
        let (rec, prog) = make_ctx_data("resolve", "stack", sample_set.clone());
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        let targets = [
            TargetRequirement::Creature,
            TargetRequirement::CreatureOrPlaneswalker,
        ];
        let mut derivs = Vec::new();

        for (sample, expected_scope) in [
            (
                sample_set,
                TemporaryCopyScope::AllOtherCreatures { model: 0 },
            ),
            (
                json!({
                    "op": "copy_until_end_of_turn",
                    "source": "$source.zone_object",
                    "target": "$target.0",
                    "temporary_self_copy_version": 1
                }),
                TemporaryCopyScope::SourceFromTarget {
                    model: 0,
                    copy_exception: None,
                },
            ),
            (
                json!({
                    "op": "copy_until_end_of_turn",
                    "model": "$target.1",
                    "recipient": "$target.0",
                    "controlled_artifact_copy_version": 1
                }),
                TemporaryCopyScope::TargetFromTarget {
                    receiver: 0,
                    model: 1,
                },
            ),
        ] {
            assert_eq!(
                lower_copy_until_end_of_turn(&ctx, as_map(&sample), &targets, &mut derivs).unwrap(),
                Operation::CopyUntilEndOfTurn {
                    scope: expected_scope,
                    duration: Duration::UntilEndOfTurn,
                }
            );
        }

        assert_missing_variant(
            lower_copy_until_end_of_turn(
                &ctx,
                as_map(&json!({
                    "op": "copy_until_end_of_turn",
                    "source": "$source.zone_object",
                    "linked_entry_vehicle_copy": 1
                })),
                &targets,
                &mut derivs,
            ),
            "LinkedEntryExile",
        );

        let bad = json!({ "op": "copy_until_end_of_turn", "source": "$source.zone_object" });
        let msg = lower_copy_until_end_of_turn(&ctx, as_map(&bad), &targets, &mut derivs)
            .unwrap_err()
            .message;
        assert!(!msg.contains("missing artifact variant"));
    }

    #[test]
    fn choose_flip_and_offer_validate_closed_contracts() {
        let flip = json!({ "op": "flip_source_permanent", "card": "$source.zone_object" });
        let (rec, prog) = make_ctx_data("trigger", "battlefield", flip.clone());
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        let targets = [TargetRequirement::Creature];
        let mut derivs = Vec::new();

        assert_missing_variant(
            lower_flip_source_permanent(&ctx, as_map(&flip), &[], &mut derivs),
            "Operation::FlipSourcePermanent",
        );

        let choose = json!({
            "op": "choose_temporary_copy_subject",
            "player": "$controller",
            "receivers": ["$target.0"],
            "schema_version": 1,
            "scope": "nonlegendary_for_one_target"
        });
        assert_missing_variant(
            lower_choose_temporary_copy_subject(&ctx, as_map(&choose), &targets, &mut derivs),
            "NonlegendaryForOneTarget",
        );

        let offer = json!({
            "op": "offer_temporary_occurrence_copy",
            "player": "$controller",
            "receiver": "$source.zone_object",
            "schema_version": 1,
            "copy_spec": {
                "cleanup": "none",
                "exception": {
                    "add_ability_fragments": [],
                    "add_card_types": [],
                    "add_keywords": [],
                    "add_subtypes": [],
                    "colors": null,
                    "creature_subtypes": null,
                    "power": null,
                    "remove_legendary": false,
                    "schema_version": 1,
                    "toughness": null
                },
                "keyword_duration": "zone_object",
                "origin": "event_object",
                "schema_version": 1,
                "temporary_keywords": []
            }
        });
        assert_missing_variant(
            lower_offer_temporary_occurrence_copy(&ctx, as_map(&offer), &[], &mut derivs),
            "has_exception: false",
        );
    }

    #[test]
    fn copy_until_end_of_turn_enforces_exact_version_contracts() {
        let shifting_woodland = json!({
            "op": "copy_until_end_of_turn",
            "source": "$source.zone_object",
            "target": "$target.0",
            "temporary_self_copy_version": 3
        });
        let (rec, prog) = make_ctx_data("activate", "battlefield", shifting_woodland.clone());
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        let targets = [TargetRequirement::Creature];
        let mut derivs = Vec::new();

        assert_eq!(
            lower_copy_until_end_of_turn(&ctx, as_map(&shifting_woodland), &targets, &mut derivs)
                .unwrap(),
            Operation::CopyUntilEndOfTurn {
                scope: TemporaryCopyScope::SourceFromGraveyardTarget {
                    model: 0,
                    copy_exception: None,
                },
                duration: Duration::UntilEndOfTurn,
            }
        );

        let lazav = json!({
            "op": "copy_until_end_of_turn",
            "source": "$source.zone_object",
            "target": "$target.0",
            "retained_name": "Lazav, the Multifarious",
            "announced_graveyard_copy_version": 1
        });
        assert_missing_variant(
            lower_copy_until_end_of_turn(&ctx, as_map(&lazav), &targets, &mut derivs),
            "exception: Some(RetainedName)",
        );

        let sunfrill = json!({
            "op": "copy_until_end_of_turn",
            "source": "$source.zone_object",
            "target": "$target.0",
            "name": "Sunfrill Imitator",
            "persistent_self_copy_trigger_version": 2
        });
        assert_missing_variant(
            lower_copy_until_end_of_turn(&ctx, as_map(&sunfrill), &targets, &mut derivs),
            "RetainTriggerAndName",
        );

        // Unsupported copy_exception overrides fail closed.
        for bad_exc in [
            json!({
                "op": "copy_until_end_of_turn",
                "source": "$source.zone_object",
                "target": "$target.0",
                "temporary_self_copy_version": 2,
                "copy_exception": {
                    "schema_version": 1,
                    "add_ability_fragments": ["granted_ability"],
                    "add_card_types": [],
                    "add_keywords": [],
                    "add_subtypes": [],
                    "colors": null,
                    "creature_subtypes": null,
                    "power": null,
                    "remove_legendary": false,
                    "toughness": null
                }
            }),
            json!({
                "op": "copy_until_end_of_turn",
                "source": "$source.zone_object",
                "target": "$target.0",
                "temp_self_copy_exception_version": 1,
                "copy_exception": {
                    "schema_version": 9,
                    "add_ability_fragments": [],
                    "add_card_types": [],
                    "add_keywords": [],
                    "add_subtypes": [],
                    "add_supertypes": ["Legendary"],
                    "colors": null,
                    "creature_subtypes": null,
                    "name": null,
                    "power": null,
                    "remove_legendary": false,
                    "toughness": null
                }
            }),
        ] {
            let msg = lower_copy_until_end_of_turn(&ctx, as_map(&bad_exc), &targets, &mut derivs)
                .unwrap_err()
                .message;
            assert!(
                msg.contains("not representable on TokenCopyException"),
                "got {msg}"
            );
        }

        // Reject mismatched (version, scope) and missing copy_exception on v2
        for bad in [
            json!({
                "op": "copy_until_end_of_turn",
                "scope": "all_other_creatures",
                "target": "$target.0",
                "temporary_creature_copy_set_version": 2
            }),
            json!({
                "op": "copy_until_end_of_turn",
                "source": "$source.zone_object",
                "target": "$target.0",
                "temporary_self_copy_version": 2
            }),
            json!({
                "op": "copy_until_end_of_turn",
                "source": "$source.zone_object",
                "target": "$target.0",
                "announced_graveyard_copy_version": 1
            }),
            json!({
                "op": "copy_until_end_of_turn",
                "source": "$source.zone_object",
                "target": "$target.0",
                "persistent_self_copy_trigger_version": 1,
                "name": "Unexpected"
            }),
        ] {
            let msg = lower_copy_until_end_of_turn(&ctx, as_map(&bad), &targets, &mut derivs)
                .unwrap_err()
                .message;
            assert!(!msg.contains("missing artifact variant"), "got {msg}");
        }
    }
}
