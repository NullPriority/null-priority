//! Lowering for generic closed `choose_option`, narrowly admitted closed-option
//! marker shapes (`combat_keyword_share_version: 3`,
//! `combat_artifact_counter_choice: 1`, `optional_source_damage: 1 | 3`,
//! `own_graveyard_type_choice_version: 1`, `chosen_type_tap_state: 1`,
//! `target_keyword_removal_choice_version: 1`,
//! `chosen_card_type_target_protection_version: 2`,
//! `chosen_permanent_type_destruction: 1`), protection-color branch
//! lowerings backed by `Modifier.protection`, and `choose_objects`
//! (`controlled_return` v1/v2).
//!
//! Explicitly rejects all other marker-subsystem variants (e.g. `venture`,
//! `take_initiative`, `entry_return_payment_version` [handled by
//! `w7_inst_graveyard_mill::lower_entry_return_payment`],
//! `optional_source_damage` v2, `collective_source_damage`, `ripple`,
//! `demonstrate`, `bounded_hand_cast`, `controlled_return` v3) so unsupported
//! contracts never silently drop semantics.

pub(crate) mod apnap_draw_hand;
pub(crate) mod damage_source;
pub(crate) mod designations;
pub(crate) mod keep_permanents;
pub(crate) mod mana_payment;
pub(crate) mod mana_payment_sacrifice_opt;
pub(crate) mod modes_emblems_choice;
pub(crate) mod payments_reflexive_opt;

pub(crate) mod apnap;
pub(crate) mod modes;
pub(crate) mod payments;

use std::collections::BTreeSet;

use serde_json::{Map, Value};

use _np_rules_native::game::artifacts::action_targets::TargetRequirement;
use _np_rules_native::game::artifacts::instruction::{
    CounterKind, Operation, PublicZoneRelationAxis, PublicZoneSeatScope, PublicZoneSelection,
    RecipientRef,
};
use _np_rules_native::game::artifacts::instruction_path::InstructionBranch;
use _np_rules_native::game::artifacts::object_predicate::ControllerRelation;
use _np_rules_native::game::artifacts::protection::{
    ProtectionColorCount, ProtectionPredicate, ProtectionQuality,
};
use _np_rules_native::game::artifacts::{
    ApnapAction, ApnapSelection, ApnapZone, CardType, ManaColor, TokenDefinition,
};
use _np_rules_native::game::layers::Modifier;
use _np_rules_native::game::state::Zone;

use super::context::{
    LoweringContext, LoweringResult, card_type_from_name, err, keyword_from_name,
};
use super::instructions::lower_instruction_with_derivatives;
use super::predicates::lower_object_predicate_ext;

const CHOOSE_OPTION_REQUIRED_KEYS: &[&str] =
    &["op", "player", "prompt", "options", "then_by_choice"];
const CHOOSE_OPTION_ALLOWED_KEYS: &[&str] = &[
    "op",
    "player",
    "prompt",
    "options",
    "then_by_choice",
    "target",
];
const MAX_CHOOSE_OPTION_CHOICES: usize = 16;

const CONTROLLED_RETURN_KEYS: &[&str] = &["schema_version", "minimum", "maximum", "predicate"];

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

fn is_permanent_card_type(card_type: CardType) -> bool {
    matches!(
        card_type,
        CardType::Artifact
            | CardType::Battle
            | CardType::Creature
            | CardType::Enchantment
            | CardType::Land
            | CardType::Planeswalker
    )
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
        let branch_arr = branches_map[id]
            .as_array()
            .ok_or_else(|| err(format!("`{LABEL}.then_by_choice[{id}]` must be an array")))?;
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
        let lowered =
            lower_instruction_with_derivatives(&child_ctx, &branch_arr[0], targets, derivatives)?;
        lowered_options.push(vec![lowered]);
    }

    let op = Operation::ChooseOption {
        player: RecipientRef::Controller,
        options: lowered_options,
        target: None,
    };
    op.validate().map_err(|_| {
        err("`choose_option.combat_keyword_share_version` failed Operation::validate")
    })?;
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
        let branch_arr = branches_map[id]
            .as_array()
            .ok_or_else(|| err(format!("`{LABEL}.then_by_choice[{id}]` must be an array")))?;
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
    op.validate().map_err(|_| {
        err("`choose_option.combat_artifact_counter_choice` failed Operation::validate")
    })?;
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
        let child_ctx =
            ctx.with_instruction_child(InstructionBranch::OptionBranch { index: 1 }, item_idx);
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

/// Lower `choose_option` with `own_graveyard_type_choice_version: 1` (Creeping Renaissance pattern).
///
/// Closed shape:
/// - Exact keys: `op`, `player`, `prompt`, `options`, `then_by_choice`, `own_graveyard_type_choice_version`
/// - `own_graveyard_type_choice_version` == `1`, `player` == `"$controller"`, `targets` empty
/// - Each option id names a permanent `CardType` (`artifact`, `battle`, `creature`,
///   `enchantment`, `land`, `planeswalker`).
/// - Each branch contains a single `move_public_zone_set` op lowering to
///   `PublicZoneSelection::Filtered { origin: Graveyard, destination: Hand, axis: Owner, scope: Actor, exclude_source: false, predicate }`
///   with `predicate.types_all == [chosen_type]`, `predicate.token == Some(false)`, and empty `types_any`/`excluded_types`.
fn lower_own_graveyard_type_choice(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    const LABEL: &str = "choose_option.own_graveyard_type_choice_version";
    require_exact_keys_in_map(
        map,
        &[
            "op",
            "player",
            "prompt",
            "options",
            "then_by_choice",
            "own_graveyard_type_choice_version",
        ],
        LABEL,
    )?;
    if map["own_graveyard_type_choice_version"].as_u64() != Some(1) {
        return Err(err(
            "`choose_option.own_graveyard_type_choice_version` only supports version 1",
        ));
    }
    if map["player"].as_str() != Some("$controller") {
        return Err(err(
            "`choose_option.own_graveyard_type_choice_version` requires `player: \"$controller\"`",
        ));
    }
    if !targets.is_empty() {
        return Err(err(
            "`choose_option.own_graveyard_type_choice_version` requires no targets",
        ));
    }
    let _prompt = exact_nonempty_str(&map["prompt"], &format!("{LABEL}.prompt"))?;
    let (option_ids, branches_map) = validate_choose_option_entries(map, LABEL)?;

    let mut lowered_options: Vec<Vec<Operation>> = Vec::with_capacity(option_ids.len());
    for (option_idx, id) in option_ids.into_iter().enumerate() {
        let expected_type = card_type_from_name(id)
            .filter(|ct| is_permanent_card_type(*ct))
            .ok_or_else(|| {
                err(format!(
                    "`{LABEL}` option id `{id}` must name a permanent card type"
                ))
            })?;
        let branch_arr = branches_map[id]
            .as_array()
            .ok_or_else(|| err(format!("`{LABEL}.then_by_choice[{id}]` must be an array")))?;
        if branch_arr.len() != 1
            || branch_arr[0].get("op").and_then(Value::as_str) != Some("move_public_zone_set")
        {
            return Err(err(format!(
                "`{LABEL}.then_by_choice[{id}]` must contain a single `move_public_zone_set` op"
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
        let lowered =
            lower_instruction_with_derivatives(&child_ctx, &branch_arr[0], targets, derivatives)?;
        let valid = matches!(
            &lowered,
            Operation::MovePublicZoneSet {
                selection: PublicZoneSelection::Filtered {
                    origin: Zone::Graveyard,
                    destination: Zone::Hand,
                    axis: PublicZoneRelationAxis::Owner,
                    scope: PublicZoneSeatScope::Actor,
                    exclude_source: false,
                    predicate,
                    battlefield_controller: None,
                    battlefield_tapped: false,
                },
            } if predicate.types_all.as_slice() == [expected_type]
                && predicate.types_any.is_empty()
                && predicate.types_none.is_empty()
                && predicate.token == Some(false)
        );
        if !valid {
            return Err(err(format!(
                "`{LABEL}.then_by_choice[{id}]` must return non-token `{id}` cards from the actor's graveyard to hand"
            )));
        }
        lowered_options.push(vec![lowered]);
    }

    let op = Operation::ChooseOption {
        player: RecipientRef::Controller,
        options: lowered_options,
        target: None,
    };
    op.validate().map_err(|_| {
        err("`choose_option.own_graveyard_type_choice_version` failed Operation::validate")
    })?;
    Ok(op)
}

/// Lower `choose_option` with `chosen_type_tap_state: 1` (Turnabout pattern).
///
/// Closed shape:
/// - Exact outer keys: `op`, `player`, `prompt`, `options`, `then_by_choice`, `chosen_type_tap_state`
/// - `chosen_type_tap_state` == `1`, `player` == `"$controller"`
/// - Exactly one `Player` or `OpponentPlayer` target
/// - Each outer option id names a permanent `CardType` (`artifact`, `creature`, `land`, etc.)
/// - Each outer branch contains a single 5-key `choose_option` with `player: "$controller"`
///   and exact inner option ids `["tap", "untap"]`
/// - Each inner branch contains a single `set_public_tap_state` targeting `$target.0`
///   with `exclude_source: false`, `tapped == (id == "tap")`, `predicate.tapped == Some(!tapped)`,
///   `predicate.zones == [Battlefield]`, `predicate.controller == Any`, and `predicate.types_all == [chosen_type]`.
fn lower_chosen_type_tap_state(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    const LABEL: &str = "choose_option.chosen_type_tap_state";
    require_exact_keys_in_map(
        map,
        &[
            "op",
            "player",
            "prompt",
            "options",
            "then_by_choice",
            "chosen_type_tap_state",
        ],
        LABEL,
    )?;
    if map["chosen_type_tap_state"].as_u64() != Some(1) {
        return Err(err(
            "`choose_option.chosen_type_tap_state` only supports version 1",
        ));
    }
    if map["player"].as_str() != Some("$controller") {
        return Err(err(
            "`choose_option.chosen_type_tap_state` requires `player: \"$controller\"`",
        ));
    }
    if !matches!(
        targets,
        [TargetRequirement::Player | TargetRequirement::OpponentPlayer]
    ) {
        return Err(err(
            "`choose_option.chosen_type_tap_state` requires exactly one player target",
        ));
    }
    let _prompt = exact_nonempty_str(&map["prompt"], &format!("{LABEL}.prompt"))?;
    let (option_ids, branches_map) = validate_choose_option_entries(map, LABEL)?;

    let mut outer_options: Vec<Vec<Operation>> = Vec::with_capacity(option_ids.len());
    for (option_idx, outer_id) in option_ids.into_iter().enumerate() {
        let expected_type = card_type_from_name(outer_id)
            .filter(|ct| is_permanent_card_type(*ct))
            .ok_or_else(|| {
                err(format!(
                    "`{LABEL}` option id `{outer_id}` must name a permanent card type"
                ))
            })?;
        let outer_branch = branches_map[outer_id]
            .as_array()
            .ok_or_else(|| err(format!("`{LABEL}.then_by_choice[{outer_id}]` must be an array")))?;
        if outer_branch.len() != 1 {
            return Err(err(format!(
                "`{LABEL}.then_by_choice[{outer_id}]` must contain a single nested `choose_option` op"
            )));
        }
        let inner_label = format!("{LABEL}.then_by_choice[{outer_id}][0]");
        let inner_map = outer_branch[0]
            .as_object()
            .ok_or_else(|| err(format!("`{inner_label}` must be an object")))?;
        require_exact_keys_in_map(inner_map, CHOOSE_OPTION_REQUIRED_KEYS, &inner_label)?;
        if inner_map["op"].as_str() != Some("choose_option")
            || inner_map["player"].as_str() != Some("$controller")
        {
            return Err(err(format!(
                "`{inner_label}` must be a `choose_option` with `player: \"$controller\"`"
            )));
        }
        let _inner_prompt =
            exact_nonempty_str(&inner_map["prompt"], &format!("{inner_label}.prompt"))?;
        let (inner_ids, inner_branches) = validate_choose_option_entries(inner_map, &inner_label)?;
        if inner_ids != ["tap", "untap"] {
            return Err(err(format!(
                "`{inner_label}` requires exact option ids [\"tap\", \"untap\"]"
            )));
        }

        let outer_index = u16::try_from(option_idx)
            .map_err(|_| err("`choose_option` option index exceeds u16 range"))?;
        let outer_ctx = ctx.with_instruction_child(
            InstructionBranch::OptionBranch { index: outer_index },
            0,
        );
        let mut inner_options: Vec<Vec<Operation>> = Vec::with_capacity(inner_ids.len());
        for (inner_idx, inner_id) in inner_ids.into_iter().enumerate() {
            let inner_branch = inner_branches[inner_id].as_array().ok_or_else(|| {
                err(format!(
                    "`{inner_label}.then_by_choice[{inner_id}]` must be an array"
                ))
            })?;
            if inner_branch.len() != 1
                || inner_branch[0].get("op").and_then(Value::as_str)
                    != Some("set_public_tap_state")
            {
                return Err(err(format!(
                    "`{inner_label}.then_by_choice[{inner_id}]` must contain a single `set_public_tap_state` op"
                )));
            }
            let inner_index = u16::try_from(inner_idx)
                .map_err(|_| err("`choose_option` option index exceeds u16 range"))?;
            let inner_ctx = outer_ctx.with_instruction_child(
                InstructionBranch::OptionBranch { index: inner_index },
                0,
            );
            let lowered = lower_instruction_with_derivatives(
                &inner_ctx,
                &inner_branch[0],
                targets,
                derivatives,
            )?;
            let expected_tapped = inner_id == "tap";
            let valid = matches!(
                &lowered,
                Operation::SetPublicTapState {
                    predicate,
                    tapped,
                    exclude_source: false,
                    target_player: Some(0),
                } if *tapped == expected_tapped
                    && predicate.tapped == Some(!expected_tapped)
                    && predicate.zones.as_slice() == [Zone::Battlefield]
                    && predicate.controller == ControllerRelation::Any
                    && predicate.types_all.as_slice() == [expected_type]
                    && predicate.types_any.is_empty()
                    && predicate.types_none.is_empty()
            );
            if !valid {
                return Err(err(format!(
                    "`{inner_label}.then_by_choice[{inner_id}]` must set tap state={expected_tapped} on matching `{outer_id}` permanents controlled by `$target.0`"
                )));
            }
            inner_options.push(vec![lowered]);
        }

        let inner_op = Operation::ChooseOption {
            player: RecipientRef::Controller,
            options: inner_options,
            target: None,
        };
        inner_op.validate().map_err(|_| {
            err("`choose_option.chosen_type_tap_state` inner ChooseOption failed Operation::validate")
        })?;
        outer_options.push(vec![inner_op]);
    }

    let op = Operation::ChooseOption {
        player: RecipientRef::Controller,
        options: outer_options,
        target: None,
    };
    op.validate()
        .map_err(|_| err("`choose_option.chosen_type_tap_state` failed Operation::validate"))?;
    Ok(op)
}

/// Lower `choose_option` with `target_keyword_removal_choice_version: 1`
/// (Walking Sponge, Urborg patterns).
///
/// Closed shape:
/// - Exact outer keys: `op`, `player`, `prompt`, `options`, `then_by_choice`,
///   `target_keyword_removal_choice_version`
/// - `target_keyword_removal_choice_version` == `1`, `player` == `"$controller"`
/// - Exactly one battlefield permanent target (bound to `target: Some(0)`)
/// - Each branch contains a single 7-key `apply_source_characteristics_until_end_of_turn`
///   op with `card: "$target.0"`, `schema_version: 11`, `power: 0`, `toughness: 0`,
///   `keywords: []`, and single-element `remove_keywords: [id]` mapping via `keyword_from_name`.
fn lower_target_keyword_removal_choice(
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
) -> LoweringResult<Operation> {
    const LABEL: &str = "choose_option.target_keyword_removal_choice_version";
    require_exact_keys_in_map(
        map,
        &[
            "op",
            "player",
            "prompt",
            "options",
            "then_by_choice",
            "target_keyword_removal_choice_version",
        ],
        LABEL,
    )?;
    if map["target_keyword_removal_choice_version"].as_u64() != Some(1) {
        return Err(err(
            "`choose_option.target_keyword_removal_choice_version` only supports version 1",
        ));
    }
    if map["player"].as_str() != Some("$controller") {
        return Err(err(
            "`choose_option.target_keyword_removal_choice_version` requires `player: \"$controller\"`",
        ));
    }
    if targets.len() != 1 || !targets[0].is_battlefield_object() {
        return Err(err(
            "`choose_option.target_keyword_removal_choice_version` requires exactly one battlefield permanent target",
        ));
    }
    let _prompt = exact_nonempty_str(&map["prompt"], &format!("{LABEL}.prompt"))?;
    let (option_ids, branches_map) = validate_choose_option_entries(map, LABEL)?;

    let mut lowered_options: Vec<Vec<Operation>> = Vec::with_capacity(option_ids.len());
    for id in option_ids {
        let expected_kw = keyword_from_name(id).ok_or_else(|| {
            err(format!(
                "`{LABEL}` option id `{id}` is not a supported keyword"
            ))
        })?;
        let branch_arr = branches_map[id]
            .as_array()
            .ok_or_else(|| err(format!("`{LABEL}.then_by_choice[{id}]` must be an array")))?;
        if branch_arr.len() != 1 {
            return Err(err(format!(
                "`{LABEL}.then_by_choice[{id}]` must contain exactly one `apply_source_characteristics_until_end_of_turn` op"
            )));
        }
        let item = branch_arr[0].as_object().ok_or_else(|| {
            err(format!(
                "`{LABEL}.then_by_choice[{id}][0]` must be an object"
            ))
        })?;
        require_exact_keys_in_map(
            item,
            &[
                "op",
                "card",
                "schema_version",
                "power",
                "toughness",
                "keywords",
                "remove_keywords",
            ],
            &format!("{LABEL}.then_by_choice[{id}][0]"),
        )?;
        if item["op"].as_str() != Some("apply_source_characteristics_until_end_of_turn")
            || item["card"].as_str() != Some("$target.0")
            || item["schema_version"].as_u64() != Some(11)
            || item["power"].as_i64() != Some(0)
            || item["toughness"].as_i64() != Some(0)
            || item["keywords"].as_array().is_none_or(|arr| !arr.is_empty())
        {
            return Err(err(format!(
                "`{LABEL}.then_by_choice[{id}][0]` must be a keyword-removal-only `apply_source_characteristics_until_end_of_turn` (schema_version 11) on `$target.0`"
            )));
        }
        let remove_arr = item["remove_keywords"].as_array().ok_or_else(|| {
            err(format!(
                "`{LABEL}.then_by_choice[{id}][0].remove_keywords` must be an array"
            ))
        })?;
        if remove_arr.len() != 1 || remove_arr[0].as_str() != Some(id) {
            return Err(err(format!(
                "`{LABEL}.then_by_choice[{id}][0].remove_keywords` must be `[{id:?}]`"
            )));
        }
        let modifier = Modifier {
            granted_abilities: Vec::new(),
            power: 0,
            toughness: 0,
            keywords: Vec::new(),
            remove_keywords: vec![expected_kw],
            protection: Vec::new(),
        };
        if !modifier.is_valid() {
            return Err(err(format!(
                "`{LABEL}.then_by_choice[{id}][0]` failed Modifier::is_valid"
            )));
        }
        lowered_options.push(vec![Operation::ModifyTarget {
            target: 0,
            modifier,
            condition: None,
        }]);
    }

    let op = Operation::ChooseOption {
        player: RecipientRef::Controller,
        options: lowered_options,
        target: Some(0),
    };
    op.validate().map_err(|_| {
        err("`choose_option.target_keyword_removal_choice_version` failed Operation::validate")
    })?;
    Ok(op)
}

fn protection_color_from_code(raw: &str, label: &str) -> LoweringResult<ManaColor> {
    match raw {
        "W" => Ok(ManaColor::White),
        "U" => Ok(ManaColor::Blue),
        "B" => Ok(ManaColor::Black),
        "R" => Ok(ManaColor::Red),
        "G" => Ok(ManaColor::Green),
        other => Err(err(format!(
            "`{label}` unsupported protection color `{other}`"
        ))),
    }
}

fn parse_protection_color_fragment(
    fragment: &Value,
    label: &str,
) -> LoweringResult<ProtectionQuality> {
    let outer = fragment
        .as_object()
        .ok_or_else(|| err(format!("`{label}` must be an object")))?;
    require_exact_keys_in_map(outer, &["kind", "value"], label)?;
    if outer["kind"].as_str() != Some("protection") {
        return Err(err(format!("`{label}.kind` must be `\"protection\"`")));
    }
    let val = outer["value"]
        .as_object()
        .ok_or_else(|| err(format!("`{label}.value` must be an object")))?;
    require_exact_keys_in_map(
        val,
        &["schema_version", "quality_kind", "quality"],
        &format!("{label}.value"),
    )?;
    if val["schema_version"].as_u64() != Some(1) || val["quality_kind"].as_str() != Some("color") {
        return Err(err(format!(
            "`{label}.value` must be schema_version 1 with quality_kind `\"color\"`"
        )));
    }
    let code = exact_nonempty_str(&val["quality"], &format!("{label}.value.quality"))?;
    let color = protection_color_from_code(code, &format!("{label}.value.quality"))?;
    Ok(ProtectionQuality::Color(color))
}

fn parse_protection_colorless_fragment(
    fragment: &Value,
    label: &str,
) -> LoweringResult<ProtectionQuality> {
    let outer = fragment
        .as_object()
        .ok_or_else(|| err(format!("`{label}` must be an object")))?;
    require_exact_keys_in_map(outer, &["kind", "value"], label)?;
    if outer["kind"].as_str() != Some("protection") {
        return Err(err(format!("`{label}.kind` must be `\"protection\"`")));
    }
    let val = outer["value"]
        .as_object()
        .ok_or_else(|| err(format!("`{label}.value` must be an object")))?;
    require_exact_keys_in_map(
        val,
        &[
            "schema_version",
            "quality_kind",
            "quality",
            "source_predicate",
        ],
        &format!("{label}.value"),
    )?;
    if val["schema_version"].as_u64() != Some(2)
        || val["quality_kind"].as_str() != Some("predicate")
        || !val["quality"].is_null()
    {
        return Err(err(format!(
            "`{label}.value` must be schema_version 2 predicate with null quality"
        )));
    }
    let pred = val["source_predicate"]
        .as_object()
        .ok_or_else(|| err(format!("`{label}.value.source_predicate` must be an object")))?;
    require_exact_keys_in_map(
        pred,
        &[
            "color_count",
            "excluded_subtypes",
            "minimum_mana_value",
            "subtypes_all",
            "supertypes_all",
            "types_all",
        ],
        &format!("{label}.value.source_predicate"),
    )?;
    let empty_arr = |v: &Value| v.as_array().is_some_and(Vec::is_empty);
    if pred["color_count"].as_str() != Some("colorless")
        || !pred["minimum_mana_value"].is_null()
        || !empty_arr(&pred["excluded_subtypes"])
        || !empty_arr(&pred["subtypes_all"])
        || !empty_arr(&pred["supertypes_all"])
        || !empty_arr(&pred["types_all"])
    {
        return Err(err(format!(
            "`{label}.value.source_predicate` must encode only `color_count: \"colorless\"`"
        )));
    }
    let predicate = ProtectionPredicate {
        color_count: Some(ProtectionColorCount::Colorless),
        ..ProtectionPredicate::default()
    };
    predicate
        .validate()
        .map_err(|e| err(format!("`{label}` invalid ProtectionPredicate: {e}")))?;
    Ok(ProtectionQuality::Predicate(Box::new(predicate)))
}

fn protection_modifier(quality: ProtectionQuality, label: &str) -> LoweringResult<Modifier> {
    let modifier = Modifier {
        granted_abilities: Vec::new(),
        power: 0,
        toughness: 0,
        keywords: Vec::new(),
        remove_keywords: Vec::new(),
        protection: vec![quality],
    };
    if !modifier.is_valid() {
        return Err(err(format!("`{label}` failed Modifier::is_valid")));
    }
    Ok(modifier)
}

/// Try to lower closed protection-grant branch ops directly via `Modifier.protection`.
///
/// Returns `Ok(None)` when the instruction is not one of the closed protection shapes
/// so the caller falls through to `lower_instruction_with_derivatives`.
fn try_lower_protection_branch_item(
    ctx: &LoweringContext<'_>,
    item: &Value,
    targets: &[TargetRequirement],
    allow_colorless: bool,
) -> LoweringResult<Option<Operation>> {
    let Some(obj) = item.as_object() else {
        return Ok(None);
    };
    match obj.get("op").and_then(Value::as_str) {
        Some("grant_keyword_until_end_of_turn") if obj.contains_key("ability_fragment") => {
            const LABEL: &str = "choose_option.grant_keyword_until_end_of_turn";
            require_exact_keys_in_map(
                obj,
                &["op", "card", "keyword", "ability_fragment"],
                LABEL,
            )?;
            if obj["card"].as_str() != Some("$target.0")
                || obj["keyword"].as_str() != Some("Protection")
            {
                return Ok(None);
            }
            if targets.len() != 1 || !targets[0].is_battlefield_object() {
                return Err(err(format!(
                    "`{LABEL}` protection grant requires exactly one battlefield permanent target"
                )));
            }
            let fragment = &obj["ability_fragment"];
            let is_colorless = allow_colorless
                && fragment
                    .get("value")
                    .and_then(|v| v.get("quality_kind"))
                    .and_then(Value::as_str)
                    == Some("predicate");
            let quality = if is_colorless {
                parse_protection_colorless_fragment(fragment, LABEL)?
            } else {
                parse_protection_color_fragment(fragment, LABEL)?
            };
            let modifier = protection_modifier(quality, LABEL)?;
            Ok(Some(Operation::ModifyTarget {
                target: 0,
                modifier,
                condition: None,
            }))
        }
        Some("apply_source_characteristics_until_end_of_turn")
            if obj.contains_key("ability_fragments")
                && obj.get("schema_version").and_then(Value::as_u64) == Some(7)
                && obj.get("card").and_then(Value::as_str) == Some("$source.zone_object") =>
        {
            const LABEL: &str = "choose_option.source_protection_until_end_of_turn";
            require_exact_keys_in_map(
                obj,
                &[
                    "op",
                    "card",
                    "schema_version",
                    "exclude_source",
                    "printed_only",
                    "keywords",
                    "ability_fragments",
                ],
                LABEL,
            )?;
            if obj["exclude_source"].as_bool() != Some(false)
                || obj["printed_only"].as_bool() != Some(false)
                || obj["keywords"].as_array().is_none_or(|a| !a.is_empty())
            {
                return Ok(None);
            }
            let fragments = obj["ability_fragments"]
                .as_array()
                .ok_or_else(|| err(format!("`{LABEL}.ability_fragments` must be an array")))?;
            if fragments.len() != 1 {
                return Ok(None);
            }
            let quality = parse_protection_color_fragment(
                &fragments[0],
                &format!("{LABEL}.ability_fragments[0]"),
            )?;
            let modifier = protection_modifier(quality, LABEL)?;
            Ok(Some(Operation::ModifySource { modifier }))
        }
        Some("modify_all_matching_permanents_until_end_of_turn") => {
            let marker = if obj.contains_key("white_creature_protection_color") {
                "white_creature_protection_color"
            } else if obj.contains_key("controlled_creature_protection_color") {
                "controlled_creature_protection_color"
            } else if obj.contains_key("artifact_creature_protection_color") {
                "artifact_creature_protection_color"
            } else {
                return Ok(None);
            };
            const LABEL: &str = "choose_option.modify_all_protection_color";
            require_exact_keys_in_map(
                obj,
                &["op", "predicate", "power", "toughness", "keywords", marker],
                LABEL,
            )?;
            if obj["power"].as_i64() != Some(0)
                || obj["toughness"].as_i64() != Some(0)
                || obj["keywords"].as_array().is_none_or(|a| !a.is_empty())
            {
                return Err(err(format!(
                    "`{LABEL}` ({marker}) requires zero stats and empty `keywords`"
                )));
            }
            let raw_color = exact_nonempty_str(&obj[marker], &format!("{LABEL}.{marker}"))?;
            let color = protection_color_from_code(raw_color, &format!("{LABEL}.{marker}"))?;
            let predicate = lower_object_predicate_ext(
                &obj["predicate"],
                Some(&[Zone::Battlefield]),
                None,
                None,
                ctx.schema_version,
                true,
                true,
                true,
            )?;
            let expected_match = match marker {
                "white_creature_protection_color" => {
                    predicate.colors_all.as_slice() == [ManaColor::White]
                        && predicate.types_all.as_slice() == [CardType::Creature]
                }
                "controlled_creature_protection_color" => {
                    predicate.colors_all.is_empty()
                        && predicate.types_all.as_slice() == [CardType::Creature]
                }
                "artifact_creature_protection_color" => {
                    predicate.colors_all.is_empty()
                        && predicate.types_all.as_slice()
                            == [CardType::Artifact, CardType::Creature]
                }
                _ => false,
            };
            if !expected_match
                || predicate.controller != ControllerRelation::ContextController
                || predicate.zones.as_slice() != [Zone::Battlefield]
                || !predicate.types_any.is_empty()
                || !predicate.types_none.is_empty()
                || !predicate.subtypes_all.is_empty()
                || !predicate.supertypes_all.is_empty()
                || !predicate.colors_any.is_empty()
                || !predicate.keywords_all.is_empty()
                || predicate.exclude_source
                || predicate.tapped.is_some()
                || predicate.token.is_some()
                || predicate.owner.is_some()
            {
                return Err(err(format!(
                    "`{LABEL}` ({marker}) predicate does not match the closed protection-color contract"
                )));
            }
            let modifier = protection_modifier(ProtectionQuality::Color(color), LABEL)?;
            Ok(Some(Operation::ModifySelection {
                predicate,
                modifier,
            }))
        }
        _ => Ok(None),
    }
}

/// Lower `choose_option` with `chosen_card_type_target_protection_version: 2`
/// (Giver of Runes pattern: W/U/B/R/G + colorless).
///
/// Version 1 (Pippin, Guard of the Citadel) remains fail-closed because several
/// card types (`battle`, `conspiracy`, `dungeon`, `kindred`, `phenomenon`,
/// `plane`, `scheme`, `vanguard`) lack `ProtectionQuality` variants.
fn lower_chosen_card_type_target_protection(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
) -> LoweringResult<Operation> {
    const LABEL: &str = "choose_option.chosen_card_type_target_protection_version";
    require_exact_keys_in_map(
        map,
        &[
            "op",
            "player",
            "prompt",
            "options",
            "then_by_choice",
            "chosen_card_type_target_protection_version",
        ],
        LABEL,
    )?;
    if map["chosen_card_type_target_protection_version"].as_u64() != Some(2) {
        return Err(err(
            "`choose_option.chosen_card_type_target_protection_version` only supports version 2 (version 1 card types exceed ProtectionQuality)",
        ));
    }
    if map["player"].as_str() != Some("$controller") {
        return Err(err(format!(
            "`{LABEL}` requires `player: \"$controller\"`"
        )));
    }
    if targets.len() != 1 || !targets[0].is_battlefield_object() {
        return Err(err(format!(
            "`{LABEL}` requires exactly one battlefield permanent target"
        )));
    }
    let _prompt = exact_nonempty_str(&map["prompt"], &format!("{LABEL}.prompt"))?;
    let (option_ids, branches_map) = validate_choose_option_entries(map, LABEL)?;

    let mut lowered_options: Vec<Vec<Operation>> = Vec::with_capacity(option_ids.len());
    for id in option_ids {
        let branch_arr = branches_map[id]
            .as_array()
            .ok_or_else(|| err(format!("`{LABEL}.then_by_choice[{id}]` must be an array")))?;
        if branch_arr.len() != 1 {
            return Err(err(format!(
                "`{LABEL}.then_by_choice[{id}]` must contain exactly one protection grant op"
            )));
        }
        let lowered = try_lower_protection_branch_item(ctx, &branch_arr[0], targets, true)?
            .ok_or_else(|| {
                err(format!(
                    "`{LABEL}.then_by_choice[{id}][0]` must be a protection `grant_keyword_until_end_of_turn` op"
                ))
            })?;
        // Verify option id matches the lowered protection quality.
        let id_matches = match &lowered {
            Operation::ModifyTarget { modifier, .. } => match modifier.protection.as_slice() {
                [ProtectionQuality::Color(color)] => {
                    protection_color_from_code(id, LABEL).is_ok_and(|c| c == *color)
                }
                [ProtectionQuality::Predicate(pred)] => {
                    id == "colorless"
                        && pred.color_count == Some(ProtectionColorCount::Colorless)
                        && pred.types_all.is_empty()
                }
                _ => false,
            },
            _ => false,
        };
        if !id_matches {
            return Err(err(format!(
                "`{LABEL}.then_by_choice[{id}]` protection quality does not match option id `{id}`"
            )));
        }
        lowered_options.push(vec![lowered]);
    }

    let op = Operation::ChooseOption {
        player: RecipientRef::Controller,
        options: lowered_options,
        target: Some(0),
    };
    op.validate()
        .map_err(|_| err(format!("`{LABEL}` failed Operation::validate")))?;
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
/// Lower `choose_option` with `chosen_permanent_type_destruction: 1`
/// (Season of Gathering pattern).
///
/// Closed shape:
/// - Exact keys: `op`, `player`, `prompt`, `options`, `then_by_choice`,
///   `chosen_permanent_type_destruction`
/// - `chosen_permanent_type_destruction` == `1`, `player` == `"$controller"`, `targets` empty
/// - Each option id names a permanent `CardType` (`artifact`, `enchantment`, etc.)
/// - Each branch contains a single `destroy_all` op lowered via `lower_instruction_with_derivatives`.
fn lower_chosen_permanent_type_destruction(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    const LABEL: &str = "choose_option.chosen_permanent_type_destruction";
    require_exact_keys_in_map(
        map,
        &[
            "op",
            "player",
            "prompt",
            "options",
            "then_by_choice",
            "chosen_permanent_type_destruction",
        ],
        LABEL,
    )?;
    if map["chosen_permanent_type_destruction"].as_u64() != Some(1) {
        return Err(err(
            "`choose_option.chosen_permanent_type_destruction` only supports version 1",
        ));
    }
    if map["player"].as_str() != Some("$controller") {
        return Err(err(
            "`choose_option.chosen_permanent_type_destruction` requires `player: \"$controller\"`",
        ));
    }
    if !targets.is_empty() {
        return Err(err(
            "`choose_option.chosen_permanent_type_destruction` requires no targets",
        ));
    }
    let _prompt = exact_nonempty_str(&map["prompt"], &format!("{LABEL}.prompt"))?;
    let (option_ids, branches_map) = validate_choose_option_entries(map, LABEL)?;

    let mut lowered_options: Vec<Vec<Operation>> = Vec::with_capacity(option_ids.len());
    for (option_idx, id) in option_ids.into_iter().enumerate() {
        if card_type_from_name(id)
            .filter(|ct| is_permanent_card_type(*ct))
            .is_none()
        {
            return Err(err(format!(
                "`{LABEL}` option id `{id}` must name a permanent card type"
            )));
        }
        let branch_arr = branches_map[id]
            .as_array()
            .ok_or_else(|| err(format!("`{LABEL}.then_by_choice[{id}]` must be an array")))?;
        if branch_arr.len() != 1
            || branch_arr[0].get("op").and_then(Value::as_str) != Some("destroy_all")
        {
            return Err(err(format!(
                "`{LABEL}.then_by_choice[{id}]` must contain a single `destroy_all` op"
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
        let lowered =
            lower_instruction_with_derivatives(&child_ctx, &branch_arr[0], targets, derivatives)?;
        lowered_options.push(vec![lowered]);
    }

    let op = Operation::ChooseOption {
        player: RecipientRef::Controller,
        options: lowered_options,
        target: None,
    };
    op.validate().map_err(|_| {
        err("`choose_option.chosen_permanent_type_destruction` failed Operation::validate")
    })?;
    Ok(op)
}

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
    if map.contains_key("own_graveyard_type_choice_version") {
        return lower_own_graveyard_type_choice(ctx, map, targets, derivatives);
    }
    if map.contains_key("chosen_type_tap_state") {
        return lower_chosen_type_tap_state(ctx, map, targets, derivatives);
    }
    if map.contains_key("target_keyword_removal_choice_version") {
        return lower_target_keyword_removal_choice(map, targets);
    }
    if map.contains_key("chosen_card_type_target_protection_version") {
        return lower_chosen_card_type_target_protection(ctx, map, targets);
    }
    if map.contains_key("chosen_permanent_type_destruction") {
        return lower_chosen_permanent_type_destruction(ctx, map, targets, derivatives);
    }
    if map.contains_key("venture") {
        return crate::lowering::choose_option::modes_emblems_choice::lower_choose_option_venture(
            ctx,
            map,
            targets,
            derivatives,
        );
    }
    if map.contains_key("take_initiative") {
        let _spec = crate::lowering::instructions::control_stack_turns::initiative::lower_take_initiative_instruction(ctx, map)?;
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
                return Err(err("`choose_option` optional `target` must be `$target.0`"));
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
        let _label = exact_nonempty_str(
            &obj["label"],
            &format!("choose_option.options[{idx}].label"),
        )?;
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
            if let Some(prot_op) = try_lower_protection_branch_item(ctx, item, targets, false)? {
                body.push(prot_op);
            } else {
                let child_ctx = ctx.with_instruction_child(branch, item_idx);
                body.push(lower_instruction_with_derivatives(
                    &child_ctx,
                    item,
                    targets,
                    derivatives,
                )?);
            }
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
        return Err(err(
            "`choose_objects` controlled_return requires schema version 6+",
        ));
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

    let schema_version = cr_map["schema_version"]
        .as_u64()
        .ok_or_else(|| err("`controlled_return.schema_version` must be an unsigned integer"))?;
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
        return Err(err("`controlled_return.minimum` must not exceed `maximum`"));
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
        count_expr: None,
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
    use crate::lowering::input::{AbilityIR, CardProgram, CardRecord, FaceIR};
    use _np_rules_native::game::artifacts::ObjectPredicate;
    use serde_json::json;

    fn make_ctx_data(event: &str, zone: &str, caps: Vec<&str>) -> (CardRecord, CardProgram) {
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
                    count_expr: None,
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
                    count_expr: None,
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
                    count_expr: None,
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
        assert!(
            lower_controlled_return(&v6, as_map(&no_controller), &[], &mut derivatives).is_err()
        );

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
        use _np_rules_native::game::artifacts::instruction_path::InstructionPath;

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
                        Operation::CreateToken {
                            token: treasure_id, ..
                        },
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
            lower_choose_option(
                &ctx,
                as_map(&target_group),
                &creature_targets,
                &mut derivatives
            )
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
        assert!(lower_choose_option(&v5_init, as_map(&initiative), &[], &mut derivatives).is_err());

        let bad_init = json!({
            "op": "choose_option",
            "player": "$controller",
            "take_initiative": { "schema_version": 2 }
        });
        assert!(lower_choose_option(&v6_init, as_map(&bad_init), &[], &mut derivatives).is_err());
    }

    #[test]
    fn lowers_own_graveyard_type_choice_v1_and_rejects_invalid_shapes() {
        let (record, program) = make_ctx_data("resolve", "stack", vec![]);
        let ctx = LoweringContext::new(&record, &program, 6)
            .for_ability(&program.abilities[0])
            .unwrap();
        let mut derivatives = Vec::new();

        let branch = |ty: &str| {
            json!([{
                "op": "move_public_zone_set",
                "source": "$source",
                "set": {
                    "schema_version": 2,
                    "origin": "graveyard",
                    "destination": "hand",
                    "relation_axis": "owner",
                    "seat_relation": "actor",
                    "target_seat": null,
                    "exclude_source": false,
                    "battlefield_controller": null,
                    "battlefield_tapped": false,
                    "query": {
                        "zones": ["graveyard"],
                        "types_all": [ty],
                        "types_any": [],
                        "excluded_types": [],
                        "token": false
                    }
                }
            }])
        };

        let creeping = json!({
            "op": "choose_option",
            "own_graveyard_type_choice_version": 1,
            "player": "$controller",
            "prompt": "Choose a permanent type.",
            "options": [
                { "id": "artifact", "label": "Artifact" },
                { "id": "battle", "label": "Battle" },
                { "id": "creature", "label": "Creature" },
                { "id": "enchantment", "label": "Enchantment" },
                { "id": "land", "label": "Land" },
                { "id": "planeswalker", "label": "Planeswalker" }
            ],
            "then_by_choice": {
                "artifact": branch("artifact"),
                "battle": branch("battle"),
                "creature": branch("creature"),
                "enchantment": branch("enchantment"),
                "land": branch("land"),
                "planeswalker": branch("planeswalker")
            }
        });

        let op = lower_choose_option(&ctx, as_map(&creeping), &[], &mut derivatives).unwrap();
        let expected_types = [
            CardType::Artifact,
            CardType::Battle,
            CardType::Creature,
            CardType::Enchantment,
            CardType::Land,
            CardType::Planeswalker,
        ];
        match op {
            Operation::ChooseOption {
                player,
                options,
                target,
            } => {
                assert_eq!(player, RecipientRef::Controller);
                assert_eq!(target, None);
                assert_eq!(options.len(), 6);
                for (opt, ty) in options.iter().zip(expected_types) {
                    assert_eq!(
                        opt.as_slice(),
                        &[Operation::MovePublicZoneSet {
                            selection: PublicZoneSelection::Filtered {
                                origin: Zone::Graveyard,
                                destination: Zone::Hand,
                                axis: PublicZoneRelationAxis::Owner,
                                scope: PublicZoneSeatScope::Actor,
                                exclude_source: false,
                                predicate: ObjectPredicate {
                                    zones: vec![Zone::Graveyard],
                                    types_all: vec![ty],
                                    token: Some(false),
                                    ..ObjectPredicate::default()
                                },
                                battlefield_controller: None,
                                battlefield_tapped: false,
                            }
                        }]
                    );
                }
            }
            other => panic!("expected ChooseOption, got {other:?}"),
        }

        // Wrong version fails closed.
        let mut bad_ver = creeping.clone();
        bad_ver["own_graveyard_type_choice_version"] = json!(2);
        assert!(lower_choose_option(&ctx, as_map(&bad_ver), &[], &mut derivatives).is_err());

        // Non-empty targets fails closed.
        assert!(
            lower_choose_option(
                &ctx,
                as_map(&creeping),
                &[TargetRequirement::Player],
                &mut derivatives,
            )
            .is_err()
        );

        // Mismatched branch type fails closed.
        let mut bad_branch = creeping.clone();
        bad_branch["then_by_choice"]["artifact"] = branch("creature");
        assert!(lower_choose_option(&ctx, as_map(&bad_branch), &[], &mut derivatives).is_err());

        // Token filter must remain false.
        let mut bad_token = creeping.clone();
        bad_token["then_by_choice"]["artifact"][0]["set"]["query"]["token"] = json!(true);
        assert!(lower_choose_option(&ctx, as_map(&bad_token), &[], &mut derivatives).is_err());

        // Non-permanent option type fails closed.
        let non_perm = json!({
            "op": "choose_option",
            "own_graveyard_type_choice_version": 1,
            "player": "$controller",
            "prompt": "Choose a type.",
            "options": [{ "id": "instant", "label": "Instant" }],
            "then_by_choice": { "instant": branch("instant") }
        });
        assert!(lower_choose_option(&ctx, as_map(&non_perm), &[], &mut derivatives).is_err());
    }

    #[test]
    fn lowers_chosen_type_tap_state_v1_and_rejects_invalid_shapes() {
        let (record, program) = make_ctx_data("resolve", "stack", vec![]);
        let ctx = LoweringContext::new(&record, &program, 6)
            .for_ability(&program.abilities[0])
            .unwrap();
        let targets = [TargetRequirement::Player];
        let mut derivatives = Vec::new();

        let inner_choice = |ty: &str| {
            json!([{
                "op": "choose_option",
                "player": "$controller",
                "prompt": "Tap or untap the chosen type?",
                "options": [
                    { "id": "tap", "label": "Tap" },
                    { "id": "untap", "label": "Untap" }
                ],
                "then_by_choice": {
                    "tap": [{
                        "op": "set_public_tap_state",
                        "source": "$source",
                        "tapped": true,
                        "set": {
                            "controller_relation": "target_player",
                            "exclude_source": false,
                            "target_controller": "$target.0",
                            "query": {
                                "zones": ["battlefield"],
                                "types_all": [ty],
                                "types_any": [],
                                "excluded_types": [],
                                "include_phased_out": false,
                                "tapped": false
                            }
                        }
                    }],
                    "untap": [{
                        "op": "set_public_tap_state",
                        "source": "$source",
                        "tapped": false,
                        "set": {
                            "controller_relation": "target_player",
                            "exclude_source": false,
                            "target_controller": "$target.0",
                            "query": {
                                "zones": ["battlefield"],
                                "types_all": [ty],
                                "types_any": [],
                                "excluded_types": [],
                                "include_phased_out": false,
                                "tapped": true
                            }
                        }
                    }]
                }
            }])
        };

        let turnabout = json!({
            "op": "choose_option",
            "chosen_type_tap_state": 1,
            "player": "$controller",
            "prompt": "Choose artifact, creature, or land.",
            "options": [
                { "id": "artifact", "label": "Artifact" },
                { "id": "creature", "label": "Creature" },
                { "id": "land", "label": "Land" }
            ],
            "then_by_choice": {
                "artifact": inner_choice("artifact"),
                "creature": inner_choice("creature"),
                "land": inner_choice("land")
            }
        });

        let op = lower_choose_option(&ctx, as_map(&turnabout), &targets, &mut derivatives).unwrap();
        let expected_types = [CardType::Artifact, CardType::Creature, CardType::Land];
        match op {
            Operation::ChooseOption {
                player,
                options,
                target,
            } => {
                assert_eq!(player, RecipientRef::Controller);
                assert_eq!(target, None);
                assert_eq!(options.len(), 3);
                for (opt, ty) in options.iter().zip(expected_types) {
                    assert_eq!(
                        opt.as_slice(),
                        &[Operation::ChooseOption {
                            player: RecipientRef::Controller,
                            target: None,
                            options: vec![
                                vec![Operation::SetPublicTapState {
                                    predicate: ObjectPredicate {
                                        zones: vec![Zone::Battlefield],
                                        controller: ControllerRelation::Any,
                                        types_all: vec![ty],
                                        tapped: Some(false),
                                        ..ObjectPredicate::default()
                                    },
                                    tapped: true,
                                    exclude_source: false,
                                    target_player: Some(0),
                                }],
                                vec![Operation::SetPublicTapState {
                                    predicate: ObjectPredicate {
                                        zones: vec![Zone::Battlefield],
                                        controller: ControllerRelation::Any,
                                        types_all: vec![ty],
                                        tapped: Some(true),
                                        ..ObjectPredicate::default()
                                    },
                                    tapped: false,
                                    exclude_source: false,
                                    target_player: Some(0),
                                }],
                            ],
                        }]
                    );
                }
            }
            other => panic!("expected ChooseOption, got {other:?}"),
        }

        // Wrong version fails closed.
        let mut bad_ver = turnabout.clone();
        bad_ver["chosen_type_tap_state"] = json!(2);
        assert!(lower_choose_option(&ctx, as_map(&bad_ver), &targets, &mut derivatives).is_err());

        // Missing or non-player target fails closed.
        assert!(lower_choose_option(&ctx, as_map(&turnabout), &[], &mut derivatives).is_err());
        assert!(
            lower_choose_option(
                &ctx,
                as_map(&turnabout),
                &[TargetRequirement::Creature],
                &mut derivatives,
            )
            .is_err()
        );

        // Inverted query tapped polarity fails closed.
        let mut bad_polarity = turnabout.clone();
        bad_polarity["then_by_choice"]["artifact"][0]["then_by_choice"]["tap"][0]["set"]["query"]
            ["tapped"] = json!(true);
        assert!(
            lower_choose_option(&ctx, as_map(&bad_polarity), &targets, &mut derivatives).is_err()
        );

        // Mismatched type in inner set_public_tap_state fails closed.
        let mut bad_type = turnabout.clone();
        bad_type["then_by_choice"]["land"][0]["then_by_choice"]["untap"][0]["set"]["query"]
            ["types_all"] = json!(["artifact"]);
        assert!(lower_choose_option(&ctx, as_map(&bad_type), &targets, &mut derivatives).is_err());
    }

    #[test]
    fn lowers_target_keyword_removal_choice_v1_and_rejects_invalid_shapes() {
        use _np_rules_native::game::artifacts::Keyword;

        let (record, program) = make_ctx_data(
            "activate",
            "battlefield",
            vec![
                "continuous.resolution.fixed_characteristics_until_end_of_turn",
                "continuous.resolution.fixed_keyword_removal",
                "target.revalidate_resolution",
            ],
        );
        let ctx = LoweringContext::new(&record, &program, 6)
            .for_ability(&program.abilities[0])
            .unwrap();
        let targets = [TargetRequirement::Creature];
        let mut derivatives = Vec::new();

        let branch = |kw: &str| {
            json!([{
                "card": "$target.0",
                "keywords": [],
                "op": "apply_source_characteristics_until_end_of_turn",
                "power": 0,
                "remove_keywords": [kw],
                "schema_version": 11,
                "toughness": 0
            }])
        };

        let walking_sponge = json!({
            "op": "choose_option",
            "options": [
                { "id": "Flying", "label": "Flying" },
                { "id": "First Strike", "label": "First Strike" },
                { "id": "Trample", "label": "Trample" }
            ],
            "player": "$controller",
            "prompt": "Choose a keyword to remove.",
            "target_keyword_removal_choice_version": 1,
            "then_by_choice": {
                "First Strike": branch("First Strike"),
                "Flying": branch("Flying"),
                "Trample": branch("Trample")
            }
        });

        let op =
            lower_choose_option(&ctx, as_map(&walking_sponge), &targets, &mut derivatives).unwrap();
        assert_eq!(
            op,
            Operation::ChooseOption {
                player: RecipientRef::Controller,
                target: Some(0),
                options: vec![
                    vec![Operation::ModifyTarget {
                        target: 0,
                        modifier: Modifier {
                            granted_abilities: Vec::new(),
                            power: 0,
                            toughness: 0,
                            keywords: Vec::new(),
                            remove_keywords: vec![Keyword::Flying],
                            protection: Vec::new(),
                        },
                        condition: None,
                    }],
                    vec![Operation::ModifyTarget {
                        target: 0,
                        modifier: Modifier {
                            granted_abilities: Vec::new(),
                            power: 0,
                            toughness: 0,
                            keywords: Vec::new(),
                            remove_keywords: vec![Keyword::FirstStrike],
                            protection: Vec::new(),
                        },
                        condition: None,
                    }],
                    vec![Operation::ModifyTarget {
                        target: 0,
                        modifier: Modifier {
                            granted_abilities: Vec::new(),
                            power: 0,
                            toughness: 0,
                            keywords: Vec::new(),
                            remove_keywords: vec![Keyword::Trample],
                            protection: Vec::new(),
                        },
                        condition: None,
                    }],
                ],
            }
        );

        // Wrong version fails closed.
        let mut bad_ver = walking_sponge.clone();
        bad_ver["target_keyword_removal_choice_version"] = json!(2);
        assert!(lower_choose_option(&ctx, as_map(&bad_ver), &targets, &mut derivatives).is_err());

        // Missing or non-permanent target fails closed.
        assert!(lower_choose_option(&ctx, as_map(&walking_sponge), &[], &mut derivatives).is_err());
        assert!(
            lower_choose_option(
                &ctx,
                as_map(&walking_sponge),
                &[TargetRequirement::Player],
                &mut derivatives,
            )
            .is_err()
        );

        // Non-zero power fails closed.
        let mut bad_power = walking_sponge.clone();
        bad_power["then_by_choice"]["Flying"][0]["power"] = json!(-1);
        assert!(lower_choose_option(&ctx, as_map(&bad_power), &targets, &mut derivatives).is_err());

        // Non-empty granted keywords fails closed.
        let mut bad_grant = walking_sponge.clone();
        bad_grant["then_by_choice"]["Flying"][0]["keywords"] = json!(["Reach"]);
        assert!(lower_choose_option(&ctx, as_map(&bad_grant), &targets, &mut derivatives).is_err());

        // Mismatched remove_keywords fails closed.
        let mut bad_kw = walking_sponge.clone();
        bad_kw["then_by_choice"]["Flying"][0]["remove_keywords"] = json!(["Trample"]);
        assert!(lower_choose_option(&ctx, as_map(&bad_kw), &targets, &mut derivatives).is_err());
    }

    #[test]
    fn lowers_target_protection_color_choice_mother_of_runes_and_wishmonger() {
        let (record, program) = make_ctx_data("activate", "battlefield", vec![]);
        let ctx = LoweringContext::new(&record, &program, 6)
            .for_ability(&program.abilities[0])
            .unwrap();
        let targets = [TargetRequirement::Creature];
        let mut derivatives = Vec::new();

        let branch = |c: &str| {
            json!([{
                "op": "grant_keyword_until_end_of_turn",
                "card": "$target.0",
                "keyword": "Protection",
                "ability_fragment": {
                    "kind": "protection",
                    "value": {
                        "schema_version": 1,
                        "quality_kind": "color",
                        "quality": c
                    }
                }
            }])
        };

        let mother = json!({
            "op": "choose_option",
            "player": "$controller",
            "prompt": "Choose a protection color.",
            "options": [
                { "id": "W", "label": "White" },
                { "id": "U", "label": "Blue" },
                { "id": "B", "label": "Black" },
                { "id": "R", "label": "Red" },
                { "id": "G", "label": "Green" }
            ],
            "then_by_choice": {
                "W": branch("W"),
                "U": branch("U"),
                "B": branch("B"),
                "R": branch("R"),
                "G": branch("G")
            }
        });

        let op = lower_choose_option(&ctx, as_map(&mother), &targets, &mut derivatives).unwrap();
        let expected_colors = [
            ManaColor::White,
            ManaColor::Blue,
            ManaColor::Black,
            ManaColor::Red,
            ManaColor::Green,
        ];
        match op {
            Operation::ChooseOption {
                player,
                target,
                options,
            } => {
                assert_eq!(player, RecipientRef::Controller);
                assert_eq!(target, None);
                assert_eq!(options.len(), 5);
                for (opt, color) in options.iter().zip(expected_colors) {
                    assert_eq!(
                        opt.as_slice(),
                        &[Operation::ModifyTarget {
                            target: 0,
                            modifier: Modifier {
                                granted_abilities: Vec::new(),
                                power: 0,
                                toughness: 0,
                                keywords: Vec::new(),
                                remove_keywords: Vec::new(),
                                protection: vec![ProtectionQuality::Color(color)],
                            },
                            condition: None,
                        }]
                    );
                }
            }
            other => panic!("expected ChooseOption, got {other:?}"),
        }

        // Wishmonger variant with player: "$target.current_controller.0".
        let mut wishmonger = mother.clone();
        wishmonger["player"] = json!("$target.current_controller.0");
        let wm_op =
            lower_choose_option(&ctx, as_map(&wishmonger), &targets, &mut derivatives).unwrap();
        assert!(matches!(
            wm_op,
            Operation::ChooseOption {
                player: RecipientRef::TargetController { slot: 0 },
                target: Some(0),
                ..
            }
        ));

        // Reject missing target and colorless protection code.
        assert!(lower_choose_option(&ctx, as_map(&mother), &[], &mut derivatives).is_err());
        let mut bad_color = mother.clone();
        bad_color["then_by_choice"]["W"][0]["ability_fragment"]["value"]["quality"] = json!("C");
        assert!(lower_choose_option(&ctx, as_map(&bad_color), &targets, &mut derivatives).is_err());
    }

    #[test]
    fn lowers_source_protection_color_choice_jareth_pattern() {
        let (record, program) = make_ctx_data("activate", "battlefield", vec![]);
        let ctx = LoweringContext::new(&record, &program, 6)
            .for_ability(&program.abilities[0])
            .unwrap();
        let mut derivatives = Vec::new();

        let branch = |c: &str| {
            json!([{
                "op": "apply_source_characteristics_until_end_of_turn",
                "card": "$source.zone_object",
                "schema_version": 7,
                "exclude_source": false,
                "printed_only": false,
                "keywords": [],
                "ability_fragments": [{
                    "kind": "protection",
                    "value": {
                        "schema_version": 1,
                        "quality_kind": "color",
                        "quality": c
                    }
                }]
            }])
        };

        let jareth = json!({
            "op": "choose_option",
            "player": "$controller",
            "prompt": "Choose a protection color.",
            "options": [
                { "id": "W", "label": "White" },
                { "id": "G", "label": "Green" }
            ],
            "then_by_choice": {
                "W": branch("W"),
                "G": branch("G")
            }
        });

        let op = lower_choose_option(&ctx, as_map(&jareth), &[], &mut derivatives).unwrap();
        assert_eq!(
            op,
            Operation::ChooseOption {
                player: RecipientRef::Controller,
                target: None,
                options: vec![
                    vec![Operation::ModifySource {
                        modifier: Modifier {
                            granted_abilities: Vec::new(),
                            power: 0,
                            toughness: 0,
                            keywords: Vec::new(),
                            remove_keywords: Vec::new(),
                            protection: vec![ProtectionQuality::Color(ManaColor::White)],
                        },
                    }],
                    vec![Operation::ModifySource {
                        modifier: Modifier {
                            granted_abilities: Vec::new(),
                            power: 0,
                            toughness: 0,
                            keywords: Vec::new(),
                            remove_keywords: Vec::new(),
                            protection: vec![ProtectionQuality::Color(ManaColor::Green)],
                        },
                    }],
                ],
            }
        );

        // Wrong schema version or colorless rejected.
        let mut bad_color = jareth.clone();
        bad_color["then_by_choice"]["W"][0]["ability_fragments"][0]["value"]["quality"] =
            json!("C");
        assert!(lower_choose_option(&ctx, as_map(&bad_color), &[], &mut derivatives).is_err());
    }

    #[test]
    fn lowers_giver_of_runes_v2_and_rejects_pippin_v1() {
        let (record, program) = make_ctx_data("activate", "battlefield", vec![]);
        let ctx = LoweringContext::new(&record, &program, 6)
            .for_ability(&program.abilities[0])
            .unwrap();
        let targets = [TargetRequirement::Creature];
        let mut derivatives = Vec::new();

        let color_branch = |c: &str| {
            json!([{
                "op": "grant_keyword_until_end_of_turn",
                "card": "$target.0",
                "keyword": "Protection",
                "ability_fragment": {
                    "kind": "protection",
                    "value": {
                        "schema_version": 1,
                        "quality_kind": "color",
                        "quality": c
                    }
                }
            }])
        };

        let giver = json!({
            "op": "choose_option",
            "chosen_card_type_target_protection_version": 2,
            "player": "$controller",
            "prompt": "Choose colorless or a color.",
            "options": [
                { "id": "W", "label": "White" },
                { "id": "U", "label": "Blue" },
                { "id": "B", "label": "Black" },
                { "id": "R", "label": "Red" },
                { "id": "G", "label": "Green" },
                { "id": "colorless", "label": "Colorless" }
            ],
            "then_by_choice": {
                "W": color_branch("W"),
                "U": color_branch("U"),
                "B": color_branch("B"),
                "R": color_branch("R"),
                "G": color_branch("G"),
                "colorless": [{
                    "op": "grant_keyword_until_end_of_turn",
                    "card": "$target.0",
                    "keyword": "Protection",
                    "ability_fragment": {
                        "kind": "protection",
                        "value": {
                            "schema_version": 2,
                            "quality_kind": "predicate",
                            "quality": null,
                            "source_predicate": {
                                "color_count": "colorless",
                                "excluded_subtypes": [],
                                "minimum_mana_value": null,
                                "subtypes_all": [],
                                "supertypes_all": [],
                                "types_all": []
                            }
                        }
                    }
                }]
            }
        });

        let op = lower_choose_option(&ctx, as_map(&giver), &targets, &mut derivatives).unwrap();
        match op {
            Operation::ChooseOption {
                player,
                target,
                options,
            } => {
                assert_eq!(player, RecipientRef::Controller);
                assert_eq!(target, Some(0));
                assert_eq!(options.len(), 6);
                assert_eq!(
                    options[5].as_slice(),
                    &[Operation::ModifyTarget {
                        target: 0,
                        modifier: Modifier {
                            granted_abilities: Vec::new(),
                            power: 0,
                            toughness: 0,
                            keywords: Vec::new(),
                            remove_keywords: Vec::new(),
                            protection: vec![ProtectionQuality::Predicate(Box::new(
                                ProtectionPredicate {
                                    color_count: Some(ProtectionColorCount::Colorless),
                                    ..ProtectionPredicate::default()
                                }
                            ))],
                        },
                        condition: None,
                    }]
                );
            }
            other => panic!("expected ChooseOption, got {other:?}"),
        }

        // Version 1 (Pippin, Guard of the Citadel) remains fail-closed.
        let mut v1 = giver.clone();
        v1["chosen_card_type_target_protection_version"] = json!(1);
        assert!(lower_choose_option(&ctx, as_map(&v1), &targets, &mut derivatives).is_err());

        // Mismatched option id fails closed.
        let mut mismatched = giver.clone();
        mismatched["then_by_choice"]["W"] = color_branch("U");
        assert!(lower_choose_option(&ctx, as_map(&mismatched), &targets, &mut derivatives).is_err());
    }

    #[test]
    fn lowers_modify_all_protection_color_shapes_and_rejects_mismatched_predicates() {
        let (record, program) = make_ctx_data("resolve", "stack", vec![]);
        let ctx = LoweringContext::new(&record, &program, 6)
            .for_ability(&program.abilities[0])
            .unwrap();
        let mut derivatives = Vec::new();

        let make_card = |marker: &str, colors_all: Vec<&str>, types_all: Vec<&str>| {
            let branch = |c: &str| {
                let mut obj = json!({
                    "op": "modify_all_matching_permanents_until_end_of_turn",
                    "power": 0,
                    "toughness": 0,
                    "keywords": [],
                    "predicate": {
                        "zones": ["battlefield"],
                        "controller": "$controller",
                        "colors_all": colors_all,
                        "colors_any": [],
                        "types_all": types_all,
                        "types_any": [],
                        "excluded_types": [],
                        "subtypes_all": [],
                        "supertypes_all": [],
                        "keywords_all": [],
                        "exclude_ref": null,
                        "include_phased_out": false,
                        "known_to_actor": null,
                        "owner": null,
                        "tapped": null,
                        "token": null
                    }
                });
                obj[marker] = json!(c);
                json!([obj])
            };
            json!({
                "op": "choose_option",
                "player": "$controller",
                "prompt": "Choose a protection color.",
                "options": [
                    { "id": "W", "label": "White" },
                    { "id": "R", "label": "Red" }
                ],
                "then_by_choice": {
                    "W": branch("W"),
                    "R": branch("R")
                }
            })
        };

        // Brave the Elements.
        let brave = make_card("white_creature_protection_color", vec!["W"], vec!["creature"]);
        let brave_op = lower_choose_option(&ctx, as_map(&brave), &[], &mut derivatives).unwrap();
        assert!(matches!(brave_op, Operation::ChooseOption { .. }));

        // Akroma's Blessing.
        let akroma = make_card("controlled_creature_protection_color", vec![], vec!["creature"]);
        let akroma_op = lower_choose_option(&ctx, as_map(&akroma), &[], &mut derivatives).unwrap();
        assert!(matches!(akroma_op, Operation::ChooseOption { .. }));

        // Borg Incursion.
        let borg = make_card(
            "artifact_creature_protection_color",
            vec![],
            vec!["artifact", "creature"],
        );
        let borg_op = lower_choose_option(&ctx, as_map(&borg), &[], &mut derivatives).unwrap();
        assert!(matches!(borg_op, Operation::ChooseOption { .. }));

        // Mismatched predicate (white_creature_protection_color without white filter) fails closed.
        let bad_brave = make_card("white_creature_protection_color", vec![], vec!["creature"]);
        assert!(lower_choose_option(&ctx, as_map(&bad_brave), &[], &mut derivatives).is_err());
    }
}
