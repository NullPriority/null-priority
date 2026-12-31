//! Lowering for generic closed `choose_option`, narrowly admitted closed-option
//! marker shapes (`combat_keyword_share_version: 3`,
//! `combat_artifact_counter_choice: 1`, `optional_source_damage: 1 | 3`), and
//! `choose_objects` (`controlled_return` v1/v2).
//!
//! Explicitly rejects all other marker-subsystem variants (e.g. `venture`,
//! `take_initiative`, `entry_return_payment_version` [handled by
//! `w7_inst_graveyard_mill::lower_entry_return_payment`],
//! `optional_source_damage` v2, `collective_source_damage`, `ripple`,
//! `demonstrate`, `bounded_hand_cast`, `controlled_return` v3) so unsupported
//! contracts never silently drop semantics.

use std::collections::BTreeSet;

use serde_json::{Map, Value};

use crate::game::artifacts::action_targets::TargetRequirement;
use crate::game::artifacts::instruction::{CounterKind, Operation, RecipientRef};
use crate::game::artifacts::instruction_path::InstructionBranch;
use crate::game::artifacts::object_predicate::ControllerRelation;
use crate::game::artifacts::private_selection::{ApnapAction, ApnapSelection, ApnapZone};
use crate::game::artifacts::TokenDefinition;
use crate::game::state::Zone;

use super::context::{LoweringContext, LoweringError, LoweringResult};
use super::instructions::lower_instruction_with_derivatives;
use super::predicates::lower_object_predicate_ext;

const CHOOSE_OPTION_REQUIRED_KEYS: &[&str] =
    &["op", "player", "prompt", "options", "then_by_choice"];
const CHOOSE_OPTION_ALLOWED_KEYS: &[&str] =
    &["op", "player", "prompt", "options", "then_by_choice", "target"];
const MAX_CHOOSE_OPTION_CHOICES: usize = 16;

const CONTROLLED_RETURN_KEYS: &[&str] = &["schema_version", "minimum", "maximum", "predicate"];

fn err(msg: impl Into<String>) -> LoweringError {
    LoweringError::native(msg)
}

fn exact_u16(value: &Value, label: &str) -> LoweringResult<u16> {
    let raw = value
        .as_u64()
        .ok_or_else(|| err(format!("{label} must be a u16 integer")))?;
    u16::try_from(raw).map_err(|_| err(format!("{label} exceeds u16 range ({raw})")))
}

fn exact_nonempty_str<'a>(value: &'a Value, label: &str) -> LoweringResult<&'a str> {
    let text = value
        .as_str()
        .ok_or_else(|| err(format!("{label} must be a string")))?;
    if text.trim().is_empty() {
        return Err(err(format!("{label} must be a non-empty string")));
    }
    Ok(text)
}

fn exact_positive_u32(value: &Value, label: &str) -> LoweringResult<u32> {
    let raw = value
        .as_u64()
        .ok_or_else(|| err(format!("{label} must be a positive integer")))?;
    let val = u32::try_from(raw).map_err(|_| err(format!("{label} exceeds u32 range ({raw})")))?;
    if val == 0 {
        return Err(err(format!("{label} must be positive")));
    }
    Ok(val)
}

fn require_exact_keys_in_map(
    map: &Map<String, Value>,
    expected: &[&str],
    label: &str,
) -> LoweringResult<()> {
    for key in map.keys() {
        if !expected.contains(&key.as_str()) {
            return Err(err(format!("{label} has unsupported field `{key}`")));
        }
    }
    for key in expected {
        if !map.contains_key(*key) {
            return Err(err(format!("{label} missing required field `{key}`")));
        }
    }
    Ok(())
}

fn is_target_controller_info_ref(value: &Value) -> bool {
    value.as_object().is_some_and(|obj| {
        obj.len() == 3
            && obj.get("index").and_then(Value::as_u64) == Some(0)
            && obj.get("kind").and_then(Value::as_str) == Some("target_controller_information")
            && obj.get("schema_version").and_then(Value::as_u64) == Some(1)
    })
}

fn validate_choose_option_entries<'a>(
    map: &'a Map<String, Value>,
    label: &str,
) -> LoweringResult<(Vec<&'a str>, &'a Map<String, Value>)> {
    let options_arr = map["options"]
        .as_array()
        .ok_or_else(|| err(format!("`{label}.options` must be an array")))?;
    if options_arr.is_empty() || options_arr.len() > MAX_CHOOSE_OPTION_CHOICES {
        return Err(err(format!(
            "`{label}.options` length must be within 1..={MAX_CHOOSE_OPTION_CHOICES}"
        )));
    }

    let mut option_ids: Vec<&'a str> = Vec::with_capacity(options_arr.len());
    let mut seen_ids: BTreeSet<&'a str> = BTreeSet::new();
    for (idx, entry) in options_arr.iter().enumerate() {
        let obj = entry
            .as_object()
            .ok_or_else(|| err(format!("`{label}.options[{idx}]` must be an object")))?;
        if obj.len() != 2 || !obj.contains_key("id") || !obj.contains_key("label") {
            return Err(err(format!(
                "`{label}.options[{idx}]` requires exact keys `id` and `label`"
            )));
        }
        let id = exact_nonempty_str(&obj["id"], &format!("{label}.options[{idx}].id"))?;
        let _label = exact_nonempty_str(&obj["label"], &format!("{label}.options[{idx}].label"))?;
        if !seen_ids.insert(id) {
            return Err(err(format!("`{label}` has duplicate option id `{id}`")));
        }
        option_ids.push(id);
    }

    let branches_map = map["then_by_choice"]
        .as_object()
        .ok_or_else(|| err(format!("`{label}.then_by_choice` must be an object")))?;
    for key in branches_map.keys() {
        if !seen_ids.contains(key.as_str()) {
            return Err(err(format!(
                "`{label}.then_by_choice` has orphan branch key `{key}`"
            )));
        }
    }
    for id in &option_ids {
        if !branches_map.contains_key(*id) {
            return Err(err(format!(
                "`{label}.then_by_choice` missing branch for option id `{id}`"
            )));
        }
    }

    Ok((option_ids, branches_map))
}

/// Lower `choose_option` with `combat_keyword_share_version: 3` (Angelic Skirmisher pattern).
///
/// Closed shape:
/// - Exact keys: `op`, `player`, `prompt`, `options`, `then_by_choice`, `combat_keyword_share_version`
/// - `combat_keyword_share_version` == `3`, `player` == `"$controller"`, `targets` empty
/// - Each branch must contain a single `modify_all_matching_permanents_until_end_of_turn` op.
fn lower_combat_keyword_share(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    const LABEL: &str = "choose_option.combat_keyword_share_version";
    require_exact_keys_in_map(
        map,
        &[
            "op",
            "player",
            "prompt",
            "options",
            "then_by_choice",
            "combat_keyword_share_version",
        ],
        LABEL,
    )?;
    if map["combat_keyword_share_version"].as_u64() != Some(3) {
        return Err(err(
            "`choose_option.combat_keyword_share_version` only supports version 3",
        ));
    }
    if map["player"].as_str() != Some("$controller") {
        return Err(err(
            "`choose_option.combat_keyword_share_version` requires `player: \"$controller\"`",
        ));
    }
    if !targets.is_empty() {
        return Err(err(
            "`choose_option.combat_keyword_share_version` requires no targets",
        ));
    }
    let _prompt = exact_nonempty_str(&map["prompt"], &format!("{LABEL}.prompt"))?;
    let (option_ids, branches_map) = validate_choose_option_entries(map, LABEL)?;

    let mut lowered_options: Vec<Vec<Operation>> = Vec::with_capacity(option_ids.len());
    for (option_idx, id) in option_ids.into_iter().enumerate() {
        let branch_arr = branches_map[id].as_array().ok_or_else(|| {
            err(format!("`{LABEL}.then_by_choice[{id}]` must be an array"))
        })?;
        if branch_arr.len() != 1
            || branch_arr[0].get("op").and_then(Value::as_str)
                != Some("modify_all_matching_permanents_until_end_of_turn")
        {
            return Err(err(format!(
                "`{LABEL}.then_by_choice[{id}]` must be a single `modify_all_matching_permanents_until_end_of_turn` op"
            )));
        }
        let option_index = u16::try_from(option_idx)
            .map_err(|_| err("`choose_option` option index exceeds u16 range"))?;
        let child_ctx = ctx.with_instruction_child(
            InstructionBranch::OptionBranch {
                index: option_index,
            },
            0,
        );
        let lowered = lower_instruction_with_derivatives(
            &child_ctx,
            &branch_arr[0],
            targets,
            derivatives,
        )?;
        lowered_options.push(vec![lowered]);
    }

    let op = Operation::ChooseOption {
        player: RecipientRef::Controller,
        options: lowered_options,
        target: None,
    };
    op.validate()
        .map_err(|_| err("`choose_option.combat_keyword_share_version` failed Operation::validate"))?;
    Ok(op)
}

/// Lower `choose_option` with `combat_artifact_counter_choice: 1` (Inspirit, Flagship Vessel pattern).
///
/// Closed shape:
/// - Exact keys: `op`, `player`, `prompt`, `options`, `then_by_choice`, `combat_artifact_counter_choice`
/// - `combat_artifact_counter_choice` == `1`, `player` == `"$controller"`
/// - Exactly one battlefield permanent target (bound to `target: Some(0)`)
/// - Each branch must contain a single `place_counters` op targeting `"$target.0"`
///   with `source: "$stack"` and a supported counter kind (`"+1/+1"` or `"charge"`).
fn lower_combat_artifact_counter_choice(
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
) -> LoweringResult<Operation> {
    const LABEL: &str = "choose_option.combat_artifact_counter_choice";
    require_exact_keys_in_map(
        map,
        &[
            "op",
            "player",
            "prompt",
            "options",
            "then_by_choice",
            "combat_artifact_counter_choice",
        ],
        LABEL,
    )?;
    if map["combat_artifact_counter_choice"].as_u64() != Some(1) {
        return Err(err(
            "`choose_option.combat_artifact_counter_choice` only supports version 1",
        ));
    }
    if map["player"].as_str() != Some("$controller") {
        return Err(err(
            "`choose_option.combat_artifact_counter_choice` requires `player: \"$controller\"`",
        ));
    }
    if targets.len() != 1 || !targets[0].is_battlefield_object() {
        return Err(err(
            "`choose_option.combat_artifact_counter_choice` requires exactly one battlefield permanent target",
        ));
    }
    let _prompt = exact_nonempty_str(&map["prompt"], &format!("{LABEL}.prompt"))?;
    let (option_ids, branches_map) = validate_choose_option_entries(map, LABEL)?;

    let mut lowered_options: Vec<Vec<Operation>> = Vec::with_capacity(option_ids.len());
    for id in option_ids {
        let branch_arr = branches_map[id].as_array().ok_or_else(|| {
            err(format!("`{LABEL}.then_by_choice[{id}]` must be an array"))
        })?;
        if branch_arr.len() != 1 {
            return Err(err(format!(
                "`{LABEL}.then_by_choice[{id}]` must contain exactly one `place_counters` op"
            )));
        }
        let item = branch_arr[0].as_object().ok_or_else(|| {
            err(format!(
                "`{LABEL}.then_by_choice[{id}][0]` must be an object"
            ))
        })?;
        require_exact_keys_in_map(
            item,
            &["op", "card", "counter", "amount", "source"],
            &format!("{LABEL}.then_by_choice[{id}][0]"),
        )?;
        if item["op"].as_str() != Some("place_counters")
            || item["card"].as_str() != Some("$target.0")
            || item["source"].as_str() != Some("$stack")
        {
            return Err(err(format!(
                "`{LABEL}.then_by_choice[{id}][0]` must be `place_counters` on `$target.0` from `$stack`"
            )));
        }
        let kind = match item["counter"].as_str() {
            Some("+1/+1") => CounterKind::PlusOnePlusOne,
            Some("charge") => CounterKind::Charge,
            other => {
                return Err(err(format!(
                    "`{LABEL}.then_by_choice[{id}][0]` has unsupported counter kind `{other:?}`"
                )));
            }
        };
        let count = exact_positive_u32(
            &item["amount"],
            &format!("{LABEL}.then_by_choice[{id}][0].amount"),
        )?;
        lowered_options.push(vec![Operation::AddCounters {
            target: 0,
            kind,
            count,
        }]);
    }

    let op = Operation::ChooseOption {
        player: RecipientRef::Controller,
        options: lowered_options,
        target: Some(0),
    };
    op.validate()
        .map_err(|_| err("`choose_option.combat_artifact_counter_choice` failed Operation::validate"))?;
    Ok(op)
}

/// Lower `choose_option` with `optional_source_damage` version 1 or 3
/// (Risk Factor, Blazing Salvo, Dwarven Scorcher, Lava Blister, Skullscorch patterns).
///
/// Closed shape:
/// - Exact keys: `op`, `player`, `prompt`, `options`, `then_by_choice`, `optional_source_damage`
/// - `optional_source_damage` in `{1, 3}` (version 2 `milled_public_mana_damage` stays fail-closed)
/// - `targets.len() == 1`:
///   - `player: "$target.0"` requires a `Player`/`OpponentPlayer` target
///   - `player: {"index": 0, "kind": "target_controller_information", "schema_version": 1}`
///     requires a battlefield permanent target
///   - Stack-spell targets (e.g. Molten Influence) stay fail-closed to match runtime admission.
/// - Exact option ids: `["accept_damage", "decline_damage"]`
/// - `accept_damage` branch: single `damage` op from `"$source"` targeting the same ref as `player`
/// - `decline_damage` branch: lowered via `lower_instruction_with_derivatives`.
fn lower_optional_source_damage(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    const LABEL: &str = "choose_option.optional_source_damage";
    require_exact_keys_in_map(
        map,
        &[
            "op",
            "player",
            "prompt",
            "options",
            "then_by_choice",
            "optional_source_damage",
        ],
        LABEL,
    )?;
    let version = map["optional_source_damage"].as_u64();
    if !matches!(version, Some(1 | 3)) {
        return Err(err(
            "`choose_option.optional_source_damage` only supports versions 1 and 3",
        ));
    }
    if targets.len() != 1 {
        return Err(err(
            "`choose_option.optional_source_damage` requires exactly one target",
        ));
    }
    let player_val = &map["player"];
    let (player, is_player_target) = if player_val.as_str() == Some("$target.0") {
        if !matches!(
            targets[0],
            TargetRequirement::Player | TargetRequirement::OpponentPlayer
        ) {
            return Err(err(
                "`choose_option.optional_source_damage` with `player: \"$target.0\"` requires a player target",
            ));
        }
        (RecipientRef::AnnouncedTarget { slot: 0 }, true)
    } else if is_target_controller_info_ref(player_val) {
        if !targets[0].is_battlefield_object() {
            return Err(err(
                "`choose_option.optional_source_damage` with `target_controller_information` requires a battlefield permanent target",
            ));
        }
        (RecipientRef::TargetController { slot: 0 }, false)
    } else {
        return Err(err(
            "`choose_option.optional_source_damage` has unsupported `player` binding",
        ));
    };
    let _prompt = exact_nonempty_str(&map["prompt"], &format!("{LABEL}.prompt"))?;
    let (option_ids, branches_map) = validate_choose_option_entries(map, LABEL)?;
    if option_ids != ["accept_damage", "decline_damage"] {
        return Err(err(
            "`choose_option.optional_source_damage` requires exact option ids [\"accept_damage\", \"decline_damage\"]",
        ));
    }

    let accept_arr = branches_map["accept_damage"].as_array().ok_or_else(|| {
        err("`choose_option.optional_source_damage.then_by_choice[accept_damage]` must be an array")
    })?;
    if accept_arr.len() != 1 {
        return Err(err(
            "`choose_option.optional_source_damage` `accept_damage` branch must contain exactly one `damage` op",
        ));
    }
    let accept_obj = accept_arr[0].as_object().ok_or_else(|| {
        err("`choose_option.optional_source_damage` `accept_damage[0]` must be an object")
    })?;
    require_exact_keys_in_map(
        accept_obj,
        &["op", "source", "target", "amount"],
        &format!("{LABEL}.then_by_choice[accept_damage][0]"),
    )?;
    if accept_obj["op"].as_str() != Some("damage")
        || accept_obj["source"].as_str() != Some("$source")
        || &accept_obj["target"] != player_val
    {
        return Err(err(
            "`choose_option.optional_source_damage` `accept_damage` must deal damage from `$source` to `player`",
        ));
    }
    let accept_amount = exact_positive_u32(
        &accept_obj["amount"],
        &format!("{LABEL}.then_by_choice[accept_damage][0].amount"),
    )?;
    let accept_op = if is_player_target {
        Operation::Damage {
            amount: accept_amount,
            target: 0,
        }
    } else {
        Operation::DamageTo {
            amount: accept_amount,
            recipient: RecipientRef::TargetController { slot: 0 },
        }
    };

    let decline_arr = branches_map["decline_damage"].as_array().ok_or_else(|| {
        err("`choose_option.optional_source_damage.then_by_choice[decline_damage]` must be an array")
    })?;
    let mut decline_body = Vec::with_capacity(decline_arr.len());
    for (item_idx, item) in decline_arr.iter().enumerate() {
        let child_ctx = ctx.with_instruction_child(InstructionBranch::OptionBranch { index: 1 }, item_idx);
        decline_body.push(lower_instruction_with_derivatives(
            &child_ctx,
            item,
            targets,
            derivatives,
        )?);
    }

    let op = Operation::ChooseOption {
        player,
        options: vec![vec![accept_op], decline_body],
        target: Some(0),
    };
    op.validate()
        .map_err(|_| err("`choose_option.optional_source_damage` failed Operation::validate"))?;
    Ok(op)
}

/// Lower a generic closed 5/6-key `choose_option` instruction (or one of the
/// narrowly admitted marker shapes) into `Operation::ChooseOption`.
///
/// Closed shape:
/// - Required keys: `op`, `player`, `prompt`, `options`, `then_by_choice`
/// - `player`: `"$controller"`, or `"$target.current_controller.0"` (requiring
///   exactly one battlefield permanent target; binds `target: Some(0)`)
/// - Optional key: `target` (`"$target.0"`, requiring `targets.len() == 1`)
/// - Any other key (marker subsystems such as `venture`, `take_initiative`,
///   `entry_return_payment_version`, `optional_source_damage`, `collective_source_damage`,
///   etc.) fails closed.
pub(super) fn lower_choose_option(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 6 {
        return Err(err("`choose_option` requires schema version 6+"));
    }
    if map.get("op").and_then(Value::as_str) != Some("choose_option") {
        return Err(err("expected opcode `choose_option`"));
    }

    if map.contains_key("combat_keyword_share_version") {
        return lower_combat_keyword_share(ctx, map, targets, derivatives);
    }
    if map.contains_key("combat_artifact_counter_choice") {
        return lower_combat_artifact_counter_choice(map, targets);
    }
    if map.contains_key("optional_source_damage") {
        return lower_optional_source_damage(ctx, map, targets, derivatives);
    }
    if map.contains_key("venture") {
        return super::w8_inst_emblems_choice::lower_choose_option_venture(
            ctx,
            map,
            targets,
            derivatives,
        );
    }
    if map.contains_key("take_initiative") {
        let _spec = super::w8_static_ascend_init::lower_take_initiative_instruction(ctx, map)?;
        return Err(err(
            "`choose_option` has unsupported field or marker subsystem `take_initiative` (requires Operation::TakeInitiative)",
        ));
    }

    for key in map.keys() {
        if !CHOOSE_OPTION_ALLOWED_KEYS.contains(&key.as_str()) {
            return Err(err(format!(
                "`choose_option` has unsupported field or marker subsystem `{key}`"
            )));
        }
    }
    for key in CHOOSE_OPTION_REQUIRED_KEYS {
        if !map.contains_key(*key) {
            return Err(err(format!(
                "`choose_option` missing required field `{key}`"
            )));
        }
    }

    let (player, player_binds_target_0) = match map["player"].as_str() {
        Some("$controller") => (RecipientRef::Controller, false),
        Some("$target.current_controller.0") => {
            if targets.len() != 1 || !targets[0].is_battlefield_object() {
                return Err(err(
                    "`choose_option` with `player: \"$target.current_controller.0\"` requires exactly one battlefield permanent target",
                ));
            }
            (RecipientRef::TargetController { slot: 0 }, true)
        }
        _ => {
            return Err(err(
                "`choose_option` requires `player` to be `$controller` or `$target.current_controller.0`",
            ));
        }
    };
    let _prompt = exact_nonempty_str(&map["prompt"], "choose_option.prompt")?;

    let target = match map.get("target") {
        None => player_binds_target_0.then_some(0u8),
        Some(value) => {
            if value.as_str() != Some("$target.0") {
                return Err(err(
                    "`choose_option` optional `target` must be `$target.0`",
                ));
            }
            if targets.len() != 1 {
                return Err(err(
                    "`choose_option` with `target: \"$target.0\"` requires exactly one target",
                ));
            }
            Some(0u8)
        }
    };

    let options_arr = map["options"]
        .as_array()
        .ok_or_else(|| err("`choose_option.options` must be an array"))?;
    if options_arr.is_empty() || options_arr.len() > MAX_CHOOSE_OPTION_CHOICES {
        return Err(err(format!(
            "`choose_option.options` length must be within 1..={MAX_CHOOSE_OPTION_CHOICES}"
        )));
    }

    let mut option_ids: Vec<&str> = Vec::with_capacity(options_arr.len());
    let mut seen_ids: BTreeSet<&str> = BTreeSet::new();
    for (idx, entry) in options_arr.iter().enumerate() {
        let obj = entry
            .as_object()
            .ok_or_else(|| err(format!("`choose_option.options[{idx}]` must be an object")))?;
        if obj.len() != 2 || !obj.contains_key("id") || !obj.contains_key("label") {
            return Err(err(format!(
                "`choose_option.options[{idx}]` requires exact keys `id` and `label`"
            )));
        }
        let id = exact_nonempty_str(&obj["id"], &format!("choose_option.options[{idx}].id"))?;
        let _label =
            exact_nonempty_str(&obj["label"], &format!("choose_option.options[{idx}].label"))?;
        if !seen_ids.insert(id) {
            return Err(err(format!(
                "`choose_option` has duplicate option id `{id}`"
            )));
        }
        option_ids.push(id);
    }

    let branches_map = map["then_by_choice"]
        .as_object()
        .ok_or_else(|| err("`choose_option.then_by_choice` must be an object"))?;
    for key in branches_map.keys() {
        if !seen_ids.contains(key.as_str()) {
            return Err(err(format!(
                "`choose_option.then_by_choice` has orphan branch key `{key}`"
            )));
        }
    }

    let mut lowered_options: Vec<Vec<Operation>> = Vec::with_capacity(option_ids.len());
    for (option_idx, id) in option_ids.into_iter().enumerate() {
        let branch_val = branches_map.get(id).ok_or_else(|| {
            err(format!(
                "`choose_option.then_by_choice` missing branch for option id `{id}`"
            ))
        })?;
        let branch_arr = branch_val.as_array().ok_or_else(|| {
            err(format!(
                "`choose_option.then_by_choice[{id}]` must be an array"
            ))
        })?;
        let option_index = u16::try_from(option_idx)
            .map_err(|_| err("`choose_option` option index exceeds u16 range"))?;
        let branch = InstructionBranch::OptionBranch {
            index: option_index,
        };
        let mut body = Vec::with_capacity(branch_arr.len());
        for (item_idx, item) in branch_arr.iter().enumerate() {
            let child_ctx = ctx.with_instruction_child(branch, item_idx);
            body.push(lower_instruction_with_derivatives(
                &child_ctx,
                item,
                targets,
                derivatives,
            )?);
        }
        lowered_options.push(body);
    }

    let op = Operation::ChooseOption {
        player,
        options: lowered_options,
        target,
    };
    op.validate()
        .map_err(|_| err("`choose_option` failed Operation::validate"))?;
    Ok(op)
}

/// Lower `choose_objects` with `controlled_return` schema v1/v2 into `Operation::ChooseCardsApnap`.
///
/// Closed shape:
/// - Exact outer keys: `op` (`"choose_objects"`), `controlled_return`
/// - Exact inner keys: `schema_version` (`1` or `2`), `minimum`, `maximum`, `predicate`
/// - Schema v2 requires non-empty `predicate.types_any`; schema v3 and all other
///   `choose_objects` marker keys fail closed.
pub(super) fn lower_controlled_return(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 6 {
        return Err(err("`choose_objects` controlled_return requires schema version 6+"));
    }
    if map.get("op").and_then(Value::as_str) != Some("choose_objects") {
        return Err(err("expected opcode `choose_objects`"));
    }

    for key in map.keys() {
        if key != "op" && key != "controlled_return" {
            return Err(err(format!(
                "`choose_objects` has unsupported field or marker subsystem `{key}`"
            )));
        }
    }
    let cr_val = map
        .get("controlled_return")
        .ok_or_else(|| err("`choose_objects` requires `controlled_return`"))?;
    if !targets.is_empty() {
        return Err(err(
            "`choose_objects` controlled_return requires no targets",
        ));
    }

    let cr_map = cr_val
        .as_object()
        .ok_or_else(|| err("`controlled_return` must be a JSON object"))?;
    if cr_map.len() != CONTROLLED_RETURN_KEYS.len()
        || !CONTROLLED_RETURN_KEYS
            .iter()
            .all(|k| cr_map.contains_key(*k))
    {
        return Err(err(format!(
            "`controlled_return` requires exact keys {CONTROLLED_RETURN_KEYS:?}"
        )));
    }

    let schema_version = cr_map["schema_version"].as_u64().ok_or_else(|| {
        err("`controlled_return.schema_version` must be an unsigned integer")
    })?;
    if schema_version != 1 && schema_version != 2 {
        return Err(err(format!(
            "`controlled_return` schema_version `{schema_version}` is unsupported (only 1 and 2)"
        )));
    }

    let minimum = exact_u16(&cr_map["minimum"], "controlled_return.minimum")?;
    let maximum = exact_u16(&cr_map["maximum"], "controlled_return.maximum")?;
    if maximum == 0 {
        return Err(err("`controlled_return.maximum` must be positive"));
    }
    if minimum > maximum {
        return Err(err(
            "`controlled_return.minimum` must not exceed `maximum`",
        ));
    }

    let predicate = lower_object_predicate_ext(
        &cr_map["predicate"],
        Some(&[Zone::Battlefield]),
        None,
        None,
        ctx.schema_version,
        true,
        true,
        true,
    )?;
    if predicate.controller != ControllerRelation::ContextController {
        return Err(err(
            "`controlled_return.predicate` must scope `controller` to `$controller`",
        ));
    }
    if schema_version == 2 && predicate.types_any.is_empty() {
        return Err(err(
            "`controlled_return` schema_version 2 requires non-empty `predicate.types_any`",
        ));
    }

    let selection = ApnapSelection {
        players: RecipientRef::Controller,
        zone: ApnapZone::Battlefield,
        predicate,
        count: maximum,
        minimum: Some(minimum),
        hidden: false,
        action: ApnapAction::ReturnToHand,
    };
    selection
        .validate()
        .map_err(|_| err("`controlled_return` failed ApnapSelection::validate"))?;
    Ok(Operation::ChooseCardsApnap { selection })
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::game::artifacts::{CardType, ObjectPredicate};
    use crate::game::lowering::input::{AbilityIR, CardProgram, CardRecord, FaceIR};
    use serde_json::json;

    fn make_ctx_data(
        event: &str,
        zone: &str,
        caps: Vec<&str>,
    ) -> (CardRecord, CardProgram) {
        let ability = AbilityIR {
            key: format!("card-1:{event}:front:n1"),
            ability_id: format!("card-1:{event}:front:n1"),
            face_id: Some("front".to_string()),
            event: event.to_string(),
            active_zone: zone.to_string(),
            destination: (event == "resolve").then(|| "graveyard".to_string()),
            trust_level: "trusted".to_string(),
            capability_dependencies: caps.into_iter().map(str::to_string).collect(),
            coverage: vec!["generated_oracle_ir".to_string()],
            provenance: json!({ "face_id": "front" }),
            ..Default::default()
        };
        let record = CardRecord {
            oracle_id: "card-1".to_string(),
            name: "Test Card".to_string(),
            layout: "normal".to_string(),
            type_line: if event == "resolve" {
                "Sorcery"
            } else {
                "Creature"
            }
            .to_string(),
            mana_cost: Some("{1}{U}".to_string()),
            commander_legal: true,
            ..Default::default()
        };
        let program = CardProgram {
            oracle_id: "card-1".to_string(),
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

    fn as_map(value: &Value) -> &Map<String, Value> {
        value.as_object().expect("test fixture must be JSON object")
    }

    #[test]
    fn lowers_generic_choose_option_tap_untap_decline_and_optional_target() {
        let (record, program) = make_ctx_data(
            "permanent.enter.self",
            "battlefield",
            vec![
                "permanent.tap.effect",
                "target.revalidate_resolution",
                "trigger.event.normalized_zone_change",
            ],
        );
        let ctx = LoweringContext::new(&record, &program, 6)
            .for_ability(&program.abilities[0])
            .unwrap();
        let targets = [TargetRequirement::Creature];
        let mut derivatives = Vec::new();

        // 5-key shape (Ghostly Touch pattern): target lives inside branch ops.
        let five_key = json!({
            "op": "choose_option",
            "player": "$controller",
            "prompt": "Tap, untap, or leave the target unchanged.",
            "options": [
                { "id": "tap", "label": "Tap" },
                { "id": "untap", "label": "Untap" },
                { "id": "decline", "label": "Leave unchanged" }
            ],
            "then_by_choice": {
                "tap": [{ "op": "tap", "card": "$target.0" }],
                "untap": [{ "op": "untap", "card": "$target.0" }],
                "decline": []
            }
        });
        let op = lower_choose_option(&ctx, as_map(&five_key), &targets, &mut derivatives).unwrap();
        assert_eq!(
            op,
            Operation::ChooseOption {
                player: RecipientRef::Controller,
                options: vec![
                    vec![Operation::TapTarget { target: 0 }],
                    vec![Operation::UntapTarget { target: 0 }],
                    vec![],
                ],
                target: None,
            }
        );

        // 6-key shape with explicit top-level target and multi-step branch.
        let six_key = json!({
            "op": "choose_option",
            "player": "$controller",
            "prompt": "Choose an effect.",
            "target": "$target.0",
            "options": [
                { "id": "tap_draw", "label": "Tap and draw" },
                { "id": "untap", "label": "Untap" }
            ],
            "then_by_choice": {
                "tap_draw": [
                    { "op": "tap", "card": "$target.0" },
                    { "op": "draw", "player": "$controller", "count": 1, "private": true }
                ],
                "untap": [{ "op": "untap", "card": "$target.0" }]
            }
        });
        let op = lower_choose_option(&ctx, as_map(&six_key), &targets, &mut derivatives).unwrap();
        assert_eq!(
            op,
            Operation::ChooseOption {
                player: RecipientRef::Controller,
                options: vec![
                    vec![
                        Operation::TapTarget { target: 0 },
                        Operation::Draw { amount: 1 },
                    ],
                    vec![Operation::UntapTarget { target: 0 }],
                ],
                target: Some(0),
            }
        );
    }

    #[test]
    fn choose_option_rejects_duplicate_empty_ids_and_branch_mismatch() {
        let (record, program) = make_ctx_data("permanent.enter.self", "battlefield", vec![]);
        let ctx = LoweringContext::new(&record, &program, 6)
            .for_ability(&program.abilities[0])
            .unwrap();
        let mut derivatives = Vec::new();

        // Duplicate option ID.
        let dup = json!({
            "op": "choose_option",
            "player": "$controller",
            "prompt": "Pick one.",
            "options": [
                { "id": "a", "label": "A" },
                { "id": "a", "label": "A again" }
            ],
            "then_by_choice": { "a": [] }
        });
        assert!(lower_choose_option(&ctx, as_map(&dup), &[], &mut derivatives).is_err());

        // Empty / whitespace option ID.
        let empty_id = json!({
            "op": "choose_option",
            "player": "$controller",
            "prompt": "Pick one.",
            "options": [{ "id": "   ", "label": "Blank" }],
            "then_by_choice": { "   ": [] }
        });
        assert!(lower_choose_option(&ctx, as_map(&empty_id), &[], &mut derivatives).is_err());

        // Empty options array.
        let empty_opts = json!({
            "op": "choose_option",
            "player": "$controller",
            "prompt": "Pick one.",
            "options": [],
            "then_by_choice": {}
        });
        assert!(lower_choose_option(&ctx, as_map(&empty_opts), &[], &mut derivatives).is_err());

        // Empty label.
        let empty_label = json!({
            "op": "choose_option",
            "player": "$controller",
            "prompt": "Pick one.",
            "options": [{ "id": "a", "label": "" }],
            "then_by_choice": { "a": [] }
        });
        assert!(lower_choose_option(&ctx, as_map(&empty_label), &[], &mut derivatives).is_err());

        // Missing branch key.
        let missing_branch = json!({
            "op": "choose_option",
            "player": "$controller",
            "prompt": "Pick one.",
            "options": [
                { "id": "a", "label": "A" },
                { "id": "b", "label": "B" }
            ],
            "then_by_choice": { "a": [] }
        });
        assert!(lower_choose_option(&ctx, as_map(&missing_branch), &[], &mut derivatives).is_err());

        // Orphan branch key.
        let orphan_branch = json!({
            "op": "choose_option",
            "player": "$controller",
            "prompt": "Pick one.",
            "options": [{ "id": "a", "label": "A" }],
            "then_by_choice": { "a": [], "extra": [] }
        });
        assert!(lower_choose_option(&ctx, as_map(&orphan_branch), &[], &mut derivatives).is_err());
    }

    #[test]
    fn choose_option_rejects_marker_subsystems_player_target_and_v5() {
        let (record, program) = make_ctx_data("permanent.enter.self", "battlefield", vec![]);
        let v6 = LoweringContext::new(&record, &program, 6)
            .for_ability(&program.abilities[0])
            .unwrap();
        let v5 = LoweringContext::new(&record, &program, 5)
            .for_ability(&program.abilities[0])
            .unwrap();
        let mut derivatives = Vec::new();

        for marker in [
            "venture",
            "take_initiative",
            "entry_return_payment_version",
            "optional_source_damage",
            "collective_source_damage",
        ] {
            let mut obj = json!({
                "op": "choose_option",
                "player": "$controller",
                "prompt": "Pick one.",
                "options": [{ "id": "a", "label": "A" }],
                "then_by_choice": { "a": [] }
            });
            obj.as_object_mut()
                .unwrap()
                .insert(marker.to_string(), json!(1));
            let err = lower_choose_option(&v6, as_map(&obj), &[], &mut derivatives).unwrap_err();
            assert!(
                err.message.contains(marker),
                "expected error naming marker `{marker}`, got: {}",
                err.message
            );
        }

        // Non-$controller player rejected.
        let bad_player = json!({
            "op": "choose_option",
            "player": "$context.player",
            "prompt": "Pick one.",
            "options": [{ "id": "a", "label": "A" }],
            "then_by_choice": { "a": [] }
        });
        assert!(lower_choose_option(&v6, as_map(&bad_player), &[], &mut derivatives).is_err());

        // Mismatched top-level target rejected (missing target requirement).
        let bad_target = json!({
            "op": "choose_option",
            "player": "$controller",
            "prompt": "Pick one.",
            "target": "$target.0",
            "options": [{ "id": "a", "label": "A" }],
            "then_by_choice": { "a": [] }
        });
        assert!(lower_choose_option(&v6, as_map(&bad_target), &[], &mut derivatives).is_err());

        // Schema v5 rejected.
        let valid = json!({
            "op": "choose_option",
            "player": "$controller",
            "prompt": "Pick one.",
            "options": [{ "id": "a", "label": "A" }],
            "then_by_choice": { "a": [] }
        });
        assert!(lower_choose_option(&v5, as_map(&valid), &[], &mut derivatives).is_err());
    }

    #[test]
    fn lowers_controlled_return_v1_and_v2_and_rejects_invalid_shapes() {
        let (record, program) = make_ctx_data("creature.attacks", "battlefield", vec![]);
        let v6 = LoweringContext::new(&record, &program, 6)
            .for_ability(&program.abilities[0])
            .unwrap();
        let v5 = LoweringContext::new(&record, &program, 5)
            .for_ability(&program.abilities[0])
            .unwrap();
        let mut derivatives = Vec::new();

        // v1 (min=1, max=1) artifact return (Salvage Scuttler pattern).
        let v1_artifact = json!({
            "op": "choose_objects",
            "controlled_return": {
                "schema_version": 1,
                "minimum": 1,
                "maximum": 1,
                "predicate": {
                    "zones": ["battlefield"],
                    "controller": "$controller",
                    "types_all": ["artifact"],
                    "types_any": [],
                    "excluded_types": [],
                    "subtypes_all": [],
                    "supertypes_all": [],
                    "colors_all": [],
                    "colors_any": [],
                    "keywords_all": [],
                    "exclude_ref": null,
                    "include_phased_out": false,
                    "known_to_actor": true,
                    "owner": null,
                    "tapped": null,
                    "token": null
                }
            }
        });
        assert_eq!(
            lower_controlled_return(&v6, as_map(&v1_artifact), &[], &mut derivatives).unwrap(),
            Operation::ChooseCardsApnap {
                selection: ApnapSelection {
                    players: RecipientRef::Controller,
                    zone: ApnapZone::Battlefield,
                    predicate: ObjectPredicate {
                        zones: vec![Zone::Battlefield],
                        controller: ControllerRelation::ContextController,
                        types_all: vec![CardType::Artifact],
                        known_to_actor: Some(true),
                        ..ObjectPredicate::default()
                    },
                    count: 1,
                    minimum: Some(1),
                    hidden: false,
                    action: ApnapAction::ReturnToHand,
                }
            }
        );

        // v1 (min=0, max=2) land return (Kazandu Stomper pattern).
        let v1_lands = json!({
            "op": "choose_objects",
            "controlled_return": {
                "schema_version": 1,
                "minimum": 0,
                "maximum": 2,
                "predicate": {
                    "zones": ["battlefield"],
                    "controller": "$controller",
                    "types_all": ["land"],
                    "exclude_ref": "$source.zone_object"
                }
            }
        });
        assert_eq!(
            lower_controlled_return(&v6, as_map(&v1_lands), &[], &mut derivatives).unwrap(),
            Operation::ChooseCardsApnap {
                selection: ApnapSelection {
                    players: RecipientRef::Controller,
                    zone: ApnapZone::Battlefield,
                    predicate: ObjectPredicate {
                        zones: vec![Zone::Battlefield],
                        controller: ControllerRelation::ContextController,
                        types_all: vec![CardType::Land],
                        exclude_source: true,
                        ..ObjectPredicate::default()
                    },
                    count: 2,
                    minimum: Some(0),
                    hidden: false,
                    action: ApnapAction::ReturnToHand,
                }
            }
        );

        // v2 with non-empty types_any succeeds.
        let v2_valid = json!({
            "op": "choose_objects",
            "controlled_return": {
                "schema_version": 2,
                "minimum": 0,
                "maximum": 1,
                "predicate": {
                    "zones": ["battlefield"],
                    "controller": "$controller",
                    "types_any": ["creature", "artifact"]
                }
            }
        });
        assert_eq!(
            lower_controlled_return(&v6, as_map(&v2_valid), &[], &mut derivatives).unwrap(),
            Operation::ChooseCardsApnap {
                selection: ApnapSelection {
                    players: RecipientRef::Controller,
                    zone: ApnapZone::Battlefield,
                    predicate: ObjectPredicate {
                        zones: vec![Zone::Battlefield],
                        controller: ControllerRelation::ContextController,
                        types_any: vec![CardType::Artifact, CardType::Creature],
                        ..ObjectPredicate::default()
                    },
                    count: 1,
                    minimum: Some(0),
                    hidden: false,
                    action: ApnapAction::ReturnToHand,
                }
            }
        );

        // v2 with empty types_any fails closed (Cloudstone Curio pattern).
        let v2_empty = json!({
            "op": "choose_objects",
            "controlled_return": {
                "schema_version": 2,
                "minimum": 0,
                "maximum": 1,
                "predicate": {
                    "zones": ["battlefield"],
                    "controller": "$controller",
                    "types_any": []
                }
            }
        });
        assert!(lower_controlled_return(&v6, as_map(&v2_empty), &[], &mut derivatives).is_err());

        // v3 fails closed.
        let v3 = json!({
            "op": "choose_objects",
            "controlled_return": {
                "schema_version": 3,
                "minimum": 0,
                "maximum": 1,
                "predicate": {
                    "zones": ["battlefield"],
                    "controller": "$controller"
                }
            }
        });
        assert!(lower_controlled_return(&v6, as_map(&v3), &[], &mut derivatives).is_err());

        // minimum > maximum and maximum == 0 rejected.
        let bad_bounds = json!({
            "op": "choose_objects",
            "controlled_return": {
                "schema_version": 1,
                "minimum": 2,
                "maximum": 1,
                "predicate": {
                    "zones": ["battlefield"],
                    "controller": "$controller"
                }
            }
        });
        assert!(lower_controlled_return(&v6, as_map(&bad_bounds), &[], &mut derivatives).is_err());
        let zero_max = json!({
            "op": "choose_objects",
            "controlled_return": {
                "schema_version": 1,
                "minimum": 0,
                "maximum": 0,
                "predicate": {
                    "zones": ["battlefield"],
                    "controller": "$controller"
                }
            }
        });
        assert!(lower_controlled_return(&v6, as_map(&zero_max), &[], &mut derivatives).is_err());

        // Missing controller scope rejected.
        let no_controller = json!({
            "op": "choose_objects",
            "controlled_return": {
                "schema_version": 1,
                "minimum": 0,
                "maximum": 1,
                "predicate": {
                    "zones": ["battlefield"]
                }
            }
        });
        assert!(lower_controlled_return(&v6, as_map(&no_controller), &[], &mut derivatives).is_err());

        // Other choose_objects marker subsystems rejected.
        for marker in ["ripple", "demonstrate", "bounded_hand_cast"] {
            let mut obj = json!({ "op": "choose_objects" });
            obj.as_object_mut()
                .unwrap()
                .insert(marker.to_string(), json!({}));
            assert!(lower_controlled_return(&v6, as_map(&obj), &[], &mut derivatives).is_err());
        }

        // Non-empty targets and schema v5 rejected.
        assert!(
            lower_controlled_return(
                &v6,
                as_map(&v1_artifact),
                &[TargetRequirement::Creature],
                &mut derivatives,
            )
            .is_err()
        );
        assert!(lower_controlled_return(&v5, as_map(&v1_artifact), &[], &mut derivatives).is_err());
    }

    #[test]
    fn choose_option_scopes_instruction_path_for_branch_tokens() {
        use crate::game::artifacts::instruction_path::InstructionPath;

        let (record, program) = make_ctx_data(
            "permanent.enter.other",
            "battlefield",
            vec![
                "token.creation.fixed_definition",
                "trigger.event.normalized_zone_change",
                "life.change.effect",
                "mana.activated.fixed_output",
            ],
        );
        let ctx = LoweringContext::new(&record, &program, 6)
            .for_ability(&program.abilities[0])
            .unwrap()
            .for_instruction(0);
        let mut derivatives = Vec::new();

        let choice = json!({
            "op": "choose_option",
            "player": "$controller",
            "prompt": "Create a Food token or a Treasure token.",
            "options": [
                { "id": "food", "label": "Food" },
                { "id": "treasure", "label": "Treasure" }
            ],
            "then_by_choice": {
                "food": [{
                    "op": "create_token",
                    "controller": "$controller",
                    "name": "Food",
                    "quantity": 1,
                    "characteristics": {
                        "type_line": "Token Artifact \u{2014} Food",
                        "literal_token_name_version": 1,
                        "activated_ability_profile": "two_tap_sac_gain_three_life_v1",
                        "display_text": "{2}, {T}, Sacrifice this token: You gain 3 life."
                    }
                }],
                "treasure": [{
                    "op": "create_token",
                    "controller": "$controller",
                    "name": "Treasure",
                    "quantity": 1,
                    "characteristics": {
                        "type_line": "Token Artifact \u{2014} Treasure",
                        "literal_token_name_version": 1,
                        "activated_ability_profile": "tap_sac_any_color_mana_v1",
                        "display_text": "{T}, Sacrifice this token: Add one mana of any color."
                    }
                }]
            }
        });

        let op = lower_choose_option(&ctx, as_map(&choice), &[], &mut derivatives).unwrap();
        assert_eq!(derivatives.len(), 2);
        assert_eq!(derivatives[0].name, "Food");
        assert_eq!(derivatives[1].name, "Treasure");
        assert_ne!(derivatives[0].id, derivatives[1].id);
        assert!(derivatives[0].id.starts_with("token:v4:"));
        assert!(derivatives[1].id.starts_with("token:v4:"));
        assert_eq!(
            derivatives[0].instruction_path,
            Some(
                InstructionPath::flat(0)
                    .unwrap()
                    .child(InstructionBranch::OptionBranch { index: 0 }, 0)
                    .unwrap()
            )
        );
        assert_eq!(
            derivatives[1].instruction_path,
            Some(
                InstructionPath::flat(0)
                    .unwrap()
                    .child(InstructionBranch::OptionBranch { index: 1 }, 0)
                    .unwrap()
            )
        );

        match op {
            Operation::ChooseOption { options, .. } => {
                assert_eq!(options.len(), 2);
                match (&options[0][0], &options[1][0]) {
                    (
                        Operation::CreateToken { token: food_id, .. },
                        Operation::CreateToken { token: treasure_id, .. },
                    ) => {
                        assert_eq!(food_id, &derivatives[0].id);
                        assert_eq!(treasure_id, &derivatives[1].id);
                    }
                    other => panic!("expected CreateToken operations, got {other:?}"),
                }
            }
            other => panic!("expected ChooseOption operation, got {other:?}"),
        }
    }

    #[test]
    fn choose_option_accepts_target_current_controller_and_rejects_invalid_targets() {
        let (record, program) = make_ctx_data(
            "activate",
            "battlefield",
            vec![
                "permanent.tap.effect",
                "permanent.untap.effect",
                "target.revalidate_resolution",
            ],
        );
        let ctx = LoweringContext::new(&record, &program, 6)
            .for_ability(&program.abilities[0])
            .unwrap();
        let creature_targets = [TargetRequirement::Creature];
        let mut derivatives = Vec::new();

        // Implicit target binding (Wishmonger / Pale Wayfarer player pattern).
        let implicit_target = json!({
            "op": "choose_option",
            "player": "$target.current_controller.0",
            "prompt": "Choose a tap action.",
            "options": [
                { "id": "tap", "label": "Tap" },
                { "id": "untap", "label": "Untap" },
                { "id": "decline", "label": "Leave unchanged" }
            ],
            "then_by_choice": {
                "tap": [{ "op": "tap", "card": "$target.0" }],
                "untap": [{ "op": "untap", "card": "$target.0" }],
                "decline": []
            }
        });
        let op = lower_choose_option(
            &ctx,
            as_map(&implicit_target),
            &creature_targets,
            &mut derivatives,
        )
        .unwrap();
        assert_eq!(
            op,
            Operation::ChooseOption {
                player: RecipientRef::TargetController { slot: 0 },
                options: vec![
                    vec![Operation::TapTarget { target: 0 }],
                    vec![Operation::UntapTarget { target: 0 }],
                    vec![],
                ],
                target: Some(0),
            }
        );

        // Explicit target: "$target.0" also lowers with TargetController { slot: 0 }.
        let mut explicit_target = implicit_target.clone();
        explicit_target
            .as_object_mut()
            .unwrap()
            .insert("target".to_string(), json!("$target.0"));
        let op_explicit = lower_choose_option(
            &ctx,
            as_map(&explicit_target),
            &creature_targets,
            &mut derivatives,
        )
        .unwrap();
        assert_eq!(op_explicit, op);

        // Reject missing targets, non-permanent target, and multi-target lists.
        assert!(
            lower_choose_option(&ctx, as_map(&implicit_target), &[], &mut derivatives).is_err()
        );
        assert!(
            lower_choose_option(
                &ctx,
                as_map(&implicit_target),
                &[TargetRequirement::Player],
                &mut derivatives,
            )
            .is_err()
        );
        assert!(
            lower_choose_option(
                &ctx,
                as_map(&implicit_target),
                &[TargetRequirement::Creature, TargetRequirement::Creature],
                &mut derivatives,
            )
            .is_err()
        );

        // Adjacent target_group reference stays fail-closed.
        let target_group = json!({
            "op": "choose_option",
            "player": "$controller",
            "prompt": "Tap, untap, or leave unchanged.",
            "target": "$target_group.clause_0.0",
            "options": [
                { "id": "tap", "label": "Tap" },
                { "id": "decline", "label": "Leave unchanged" }
            ],
            "then_by_choice": {
                "tap": [{ "op": "tap", "card": "$target_group.clause_0.0" }],
                "decline": []
            }
        });
        assert!(
            lower_choose_option(&ctx, as_map(&target_group), &creature_targets, &mut derivatives)
                .is_err()
        );
    }

    #[test]
    fn lowers_combat_keyword_share_v3_and_rejects_invalid_shapes() {
        let (record, program) = make_ctx_data(
            "combat.begin.controller",
            "battlefield",
            vec![
                "continuous.resolution.fixed_characteristics_until_end_of_turn",
                "combat.damage.participation.strike_steps",
            ],
        );
        let ctx = LoweringContext::new(&record, &program, 6)
            .for_ability(&program.abilities[0])
            .unwrap();
        let mut derivatives = Vec::new();

        let angel = json!({
            "combat_keyword_share_version": 3,
            "op": "choose_option",
            "player": "$controller",
            "prompt": "Choose an ability for creatures you control.",
            "options": [
                { "id": "First Strike", "label": "First Strike" },
                { "id": "Vigilance", "label": "Vigilance" },
                { "id": "Lifelink", "label": "Lifelink" }
            ],
            "then_by_choice": {
                "First Strike": [{
                    "op": "modify_all_matching_permanents_until_end_of_turn",
                    "predicate": {
                        "zones": ["battlefield"],
                        "controller": "$controller",
                        "types_all": ["creature"]
                    },
                    "power": 0,
                    "toughness": 0,
                    "keywords": ["First Strike"]
                }],
                "Vigilance": [{
                    "op": "modify_all_matching_permanents_until_end_of_turn",
                    "predicate": {
                        "zones": ["battlefield"],
                        "controller": "$controller",
                        "types_all": ["creature"]
                    },
                    "power": 0,
                    "toughness": 0,
                    "keywords": ["Vigilance"]
                }],
                "Lifelink": [{
                    "op": "modify_all_matching_permanents_until_end_of_turn",
                    "predicate": {
                        "zones": ["battlefield"],
                        "controller": "$controller",
                        "types_all": ["creature"]
                    },
                    "power": 0,
                    "toughness": 0,
                    "keywords": ["Lifelink"]
                }]
            }
        });
        let op = lower_choose_option(&ctx, as_map(&angel), &[], &mut derivatives).unwrap();
        match op {
            Operation::ChooseOption {
                player,
                options,
                target,
            } => {
                assert_eq!(player, RecipientRef::Controller);
                assert_eq!(target, None);
                assert_eq!(options.len(), 3);
                for branch in &options {
                    assert_eq!(branch.len(), 1);
                    assert!(matches!(branch[0], Operation::ModifySelection { .. }));
                }
            }
            other => panic!("expected ChooseOption, got {other:?}"),
        }

        // Wrong version fails closed.
        let mut bad_ver = angel.clone();
        bad_ver
            .as_object_mut()
            .unwrap()
            .insert("combat_keyword_share_version".to_string(), json!(2));
        assert!(lower_choose_option(&ctx, as_map(&bad_ver), &[], &mut derivatives).is_err());

        // Non-empty targets fails closed.
        assert!(
            lower_choose_option(
                &ctx,
                as_map(&angel),
                &[TargetRequirement::Creature],
                &mut derivatives,
            )
            .is_err()
        );
    }

    #[test]
    fn lowers_combat_artifact_counter_choice_v1_and_rejects_invalid_shapes() {
        let (record, program) = make_ctx_data("combat.begin.controller", "battlefield", vec![]);
        let ctx = LoweringContext::new(&record, &program, 6)
            .for_ability(&program.abilities[0])
            .unwrap();
        let targets = [TargetRequirement::Creature];
        let mut derivatives = Vec::new();

        let inspirit = json!({
            "combat_artifact_counter_choice": 1,
            "op": "choose_option",
            "player": "$controller",
            "prompt": "Choose counters for the targeted artifact.",
            "options": [
                { "id": "plus", "label": "One +1/+1 counter" },
                { "id": "charge", "label": "Two charge counters" }
            ],
            "then_by_choice": {
                "plus": [{
                    "op": "place_counters",
                    "card": "$target.0",
                    "counter": "+1/+1",
                    "amount": 1,
                    "source": "$stack"
                }],
                "charge": [{
                    "op": "place_counters",
                    "card": "$target.0",
                    "counter": "charge",
                    "amount": 2,
                    "source": "$stack"
                }]
            }
        });
        let op = lower_choose_option(&ctx, as_map(&inspirit), &targets, &mut derivatives).unwrap();
        assert_eq!(
            op,
            Operation::ChooseOption {
                player: RecipientRef::Controller,
                options: vec![
                    vec![Operation::AddCounters {
                        target: 0,
                        kind: CounterKind::PlusOnePlusOne,
                        count: 1,
                    }],
                    vec![Operation::AddCounters {
                        target: 0,
                        kind: CounterKind::Charge,
                        count: 2,
                    }],
                ],
                target: Some(0),
            }
        );

        // Wrong source fails closed.
        let mut bad_src = inspirit.clone();
        bad_src["then_by_choice"]["plus"][0]["source"] = json!("$source");
        assert!(lower_choose_option(&ctx, as_map(&bad_src), &targets, &mut derivatives).is_err());

        // Unsupported counter kind fails closed.
        let mut bad_kind = inspirit.clone();
        bad_kind["then_by_choice"]["charge"][0]["counter"] = json!("loyalty");
        assert!(lower_choose_option(&ctx, as_map(&bad_kind), &targets, &mut derivatives).is_err());

        // Missing target fails closed.
        assert!(lower_choose_option(&ctx, as_map(&inspirit), &[], &mut derivatives).is_err());
    }

    #[test]
    fn lowers_optional_source_damage_v1_v3_and_rejects_v2_and_stack_targets() {
        let (record, program) = make_ctx_data(
            "resolve",
            "stack",
            vec![
                "damage.amount.positive",
                "damage.result.player_life",
                "damage.source.stack_current_or_lki",
                "target.revalidate_resolution",
                "zone.draw.library_to_hand",
            ],
        );
        let ctx = LoweringContext::new(&record, &program, 6)
            .for_ability(&program.abilities[0])
            .unwrap();
        let mut derivatives = Vec::new();

        // Risk Factor pattern (player target).
        let risk_factor = json!({
            "op": "choose_option",
            "optional_source_damage": 1,
            "player": "$target.0",
            "prompt": "Allow this source to deal damage to you?",
            "options": [
                { "id": "accept_damage", "label": "Allow 4 damage" },
                { "id": "decline_damage", "label": "The controller draws 3 cards" }
            ],
            "then_by_choice": {
                "accept_damage": [{
                    "op": "damage",
                    "source": "$source",
                    "target": "$target.0",
                    "amount": 4
                }],
                "decline_damage": [{
                    "op": "draw",
                    "player": "$controller",
                    "count": 3,
                    "private": true
                }]
            }
        });
        let op = lower_choose_option(
            &ctx,
            as_map(&risk_factor),
            &[TargetRequirement::OpponentPlayer],
            &mut derivatives,
        )
        .unwrap();
        assert_eq!(
            op,
            Operation::ChooseOption {
                player: RecipientRef::AnnouncedTarget { slot: 0 },
                options: vec![
                    vec![Operation::Damage {
                        amount: 4,
                        target: 0,
                    }],
                    vec![Operation::Draw { amount: 3 }],
                ],
                target: Some(0),
            }
        );

        // Blazing Salvo / Dwarven Scorcher pattern (target_controller_information on creature).
        let blazing_salvo = json!({
            "op": "choose_option",
            "optional_source_damage": 3,
            "player": {
                "index": 0,
                "kind": "target_controller_information",
                "schema_version": 1
            },
            "prompt": "Allow this source to deal damage to you?",
            "options": [
                { "id": "accept_damage", "label": "Allow 2 damage" },
                { "id": "decline_damage", "label": "Deal 1 damage to target creature" }
            ],
            "then_by_choice": {
                "accept_damage": [{
                    "op": "damage",
                    "source": "$source",
                    "target": {
                        "index": 0,
                        "kind": "target_controller_information",
                        "schema_version": 1
                    },
                    "amount": 2
                }],
                "decline_damage": [{
                    "op": "damage",
                    "source": "$source",
                    "target": "$target.0",
                    "amount": 1
                }]
            }
        });
        let op = lower_choose_option(
            &ctx,
            as_map(&blazing_salvo),
            &[TargetRequirement::Creature],
            &mut derivatives,
        )
        .unwrap();
        assert_eq!(
            op,
            Operation::ChooseOption {
                player: RecipientRef::TargetController { slot: 0 },
                options: vec![
                    vec![Operation::DamageTo {
                        amount: 2,
                        recipient: RecipientRef::TargetController { slot: 0 },
                    }],
                    vec![Operation::Damage {
                        amount: 1,
                        target: 0,
                    }],
                ],
                target: Some(0),
            }
        );

        // Version 2 (Combustible Gearhulk) stays fail-closed.
        let mut v2 = risk_factor.clone();
        v2.as_object_mut()
            .unwrap()
            .insert("optional_source_damage".to_string(), json!(2));
        assert!(
            lower_choose_option(
                &ctx,
                as_map(&v2),
                &[TargetRequirement::OpponentPlayer],
                &mut derivatives,
            )
            .is_err()
        );

        // Non-player target with player: "$target.0" fails closed.
        assert!(
            lower_choose_option(
                &ctx,
                as_map(&risk_factor),
                &[TargetRequirement::Creature],
                &mut derivatives,
            )
            .is_err()
        );

        // Mismatched accept_damage target fails closed.
        let mut bad_dmg_target = risk_factor.clone();
        bad_dmg_target["then_by_choice"]["accept_damage"][0]["target"] = json!("$controller");
        assert!(
            lower_choose_option(
                &ctx,
                as_map(&bad_dmg_target),
                &[TargetRequirement::OpponentPlayer],
                &mut derivatives,
            )
            .is_err()
        );
    }

    #[test]
    fn choose_option_wires_venture_and_take_initiative_fail_closed() {
        let (record_init, program_init) = make_ctx_data(
            "permanent.enter.self",
            "battlefield",
            vec!["variant.initiative.take"],
        );
        let v6_init = LoweringContext::new(&record_init, &program_init, 6)
            .for_ability(&program_init.abilities[0])
            .unwrap();
        let v5_init = LoweringContext::new(&record_init, &program_init, 5)
            .for_ability(&program_init.abilities[0])
            .unwrap();
        let (record_plain, program_plain) =
            make_ctx_data("permanent.enter.self", "battlefield", vec![]);
        let v6_plain = LoweringContext::new(&record_plain, &program_plain, 6)
            .for_ability(&program_plain.abilities[0])
            .unwrap();
        let mut derivatives = Vec::new();

        let venture = json!({
            "op": "choose_option",
            "player": "$controller",
            "venture": { "mode": "ordinary", "schema_version": 1 }
        });
        let venture_err =
            lower_choose_option(&v6_plain, as_map(&venture), &[], &mut derivatives).unwrap_err();
        assert!(
            venture_err.message.contains("venture")
                && venture_err
                    .message
                    .contains("Operation::VentureIntoDungeon"),
            "unexpected venture diagnostic: {}",
            venture_err.message
        );
        assert!(lower_choose_option(&v5_init, as_map(&venture), &[], &mut derivatives).is_err());

        let bad_venture = json!({
            "op": "choose_option",
            "player": "$controller",
            "venture": { "mode": "initiative", "schema_version": 1 }
        });
        assert!(
            lower_choose_option(&v6_plain, as_map(&bad_venture), &[], &mut derivatives).is_err()
        );

        let initiative = json!({
            "op": "choose_option",
            "player": "$controller",
            "take_initiative": { "schema_version": 1 }
        });
        let init_err =
            lower_choose_option(&v6_init, as_map(&initiative), &[], &mut derivatives).unwrap_err();
        assert!(
            init_err.message.contains("take_initiative")
                && init_err.message.contains("Operation::TakeInitiative"),
            "unexpected take_initiative diagnostic: {}",
            init_err.message
        );

        let init_no_cap =
            lower_choose_option(&v6_plain, as_map(&initiative), &[], &mut derivatives).unwrap_err();
        assert!(
            init_no_cap.message.contains("variant.initiative.take"),
            "unexpected missing-cap diagnostic: {}",
            init_no_cap.message
        );
        assert!(
            lower_choose_option(&v5_init, as_map(&initiative), &[], &mut derivatives).is_err()
        );

        let bad_init = json!({
            "op": "choose_option",
            "player": "$controller",
            "take_initiative": { "schema_version": 2 }
        });
        assert!(lower_choose_option(&v6_init, as_map(&bad_init), &[], &mut derivatives).is_err());
    }
}
