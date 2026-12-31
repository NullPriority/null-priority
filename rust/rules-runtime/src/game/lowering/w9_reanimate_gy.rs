//! Standalone closed lowering helpers for graveyard and reanimation opcodes (Wave 9).
//!
//! Covers the six requested opcodes using existing `crate::game::artifacts::*`
//! variants only (zero mirror structs, zero silent fallbacks, zero card-name dispatch):
//! - `reanimate` -> `Operation::Reanimate` / `Operation::ReanimateTargets`
//! - `return_from_graveyard` -> `Operation::ReturnToHand` / `Operation::MoveToOwnerLibrary` / `Operation::Reanimate*`
//! - `exile_graveyard` -> `Operation::MovePublicZoneSet`
//! - `exile_from_graveyard` -> `Operation::Exile` / `Operation::ExileTargets`
//! - `mill_and_return` -> fail-closed (or pre-targeted `Operation::Sequence([Mill, ReturnToHand])`)
//! - `shuffle_graveyard_into_library` -> fail-closed (`PublicZoneSelection::Filtered` rejects `Zone::Library`)
//!
//! Wave 6 corpus audit (`np_project_v6_wave6/results.jsonl` + `corpus_enriched_jsonl`):
//! - `reanimate`: 295 corpus occurrences (95 lowered, 134 blocked_native ability findings in wave 6).
//! - `return_from_graveyard`: 0 literal occurrences (corpus uses `return_graveyard_card_to_owner_hand` [80 blocked],
//!   `return_graveyard_targets_to_owner_hand` [24], `choose_own_graveyard_return` [22], `return_random_graveyard_cards` [10]).
//! - `exile_graveyard`: 0 literal occurrences (corpus uses `move_public_zone_set` and `choose_target_player_graveyard_exile` [6]).
//! - `exile_from_graveyard`: 0 literal occurrences (corpus uses `exile_public_graveyard_targets` [35],
//!   `exile_public_graveyard_card` [21]).
//! - `mill_and_return`: 0 literal occurrences (corpus uses `etb_mill_return_type_or_counter` [3]).
//! - `shuffle_graveyard_into_library`: 0 literal occurrences (corpus uses `recycle_graveyards_into_libraries` [29],
//!   `shuffle_target_player_selected_graveyard` [5]).
//!
//! Every public helper has the exact `lowering::instructions::Handler` signature so it can
//! be wired directly into `OPCODE_TABLE` with zero glue wrappers.

use serde_json::{Map, Value};

use crate::game::artifacts::action_targets::TargetRequirement;
use crate::game::artifacts::instruction::{
    EntryCounterOperand, Operation, PublicZoneRelationAxis, PublicZoneSeatScope,
    PublicZoneSelection,
};
use crate::game::artifacts::library::{LibraryInstruction, MillPlayer};
use crate::game::artifacts::object_predicate::ObjectPredicate;
use crate::game::artifacts::{CardType, TokenDefinition};
use crate::game::state::{LibraryPosition, Zone};

use super::context::{card_type_from_name, LoweringContext, LoweringError, LoweringResult};
use super::quantities::lower_counter_kind;

const CAP_REANIMATE_FIXED_TARGET: &str = "zone.reanimate.fixed_target";
const CAP_REANIMATE_CONDITIONAL_ENTRY_COUNTERS: &str =
    "zone.reanimate.conditional_entry_counters";
const CAP_REANIMATE_ENTRY_COUNTERS: &str = "zone.reanimate.entry_counters";

fn err(message: impl Into<String>) -> LoweringError {
    LoweringError::native(message)
}

fn require_exact_keys(
    map: &Map<String, Value>,
    required: &[&str],
    op: &str,
) -> LoweringResult<()> {
    for key in map.keys() {
        if !required.contains(&key.as_str()) {
            let mut got: Vec<&str> = map.keys().map(String::as_str).collect();
            got.sort_unstable();
            return Err(err(format!(
                "`{op}` has unexpected instruction fields: got {got:?}, expected {required:?}"
            )));
        }
    }
    for &key in required {
        if !map.contains_key(key) {
            return Err(err(format!("`{op}` is missing required field `{key}`")));
        }
    }
    Ok(())
}

fn require_str<'a>(map: &'a Map<String, Value>, key: &str, op: &str) -> LoweringResult<&'a str> {
    map.get(key)
        .and_then(Value::as_str)
        .ok_or_else(|| err(format!("`{op}` requires string field `{key}`")))
}

fn require_bool(map: &Map<String, Value>, key: &str, op: &str) -> LoweringResult<bool> {
    map.get(key)
        .and_then(Value::as_bool)
        .ok_or_else(|| err(format!("`{op}` requires boolean field `{key}`")))
}

fn require_positive_u32(map: &Map<String, Value>, key: &str, op: &str) -> LoweringResult<u32> {
    let raw = map
        .get(key)
        .and_then(Value::as_u64)
        .ok_or_else(|| err(format!("`{op}` requires positive integer field `{key}`")))?;
    if raw == 0 {
        return Err(err(format!("`{op}` field `{key}` must be positive")));
    }
    u32::try_from(raw)
        .map_err(|_| err(format!("`{op}` field `{key}` exceeds u32 range")))
}

fn is_spell_source(ctx: &LoweringContext<'_>) -> bool {
    ctx.current_ability
        .is_some_and(|ab| ab.event == "resolve" && ab.active_zone == "stack")
}

fn is_battlefield_admitted_source(ctx: &LoweringContext<'_>) -> bool {
    ctx.current_ability
        .is_some_and(|ab| ab.active_zone == "battlefield" && ab.event != "resolve")
}

fn is_hand_activated_source(ctx: &LoweringContext<'_>) -> bool {
    ctx.current_ability
        .is_some_and(|ab| ab.active_zone == "hand" && ab.event == "activate")
}

fn is_graveyard_target(target: &TargetRequirement) -> bool {
    matches!(
        target,
        TargetRequirement::OwnGraveyard { .. } | TargetRequirement::AnyGraveyard { .. }
    ) || matches!(
        target,
        TargetRequirement::Object { predicate } if predicate.zones == [Zone::Graveyard]
    )
}

fn is_player_target(target: &TargetRequirement) -> bool {
    matches!(
        target,
        TargetRequirement::Player | TargetRequirement::OpponentPlayer
    )
}

fn is_non_spell_graveyard_target(target: &TargetRequirement) -> bool {
    let predicate = match target {
        TargetRequirement::OwnGraveyard { predicate, .. }
        | TargetRequirement::AnyGraveyard { predicate, .. } => predicate,
        TargetRequirement::Object { predicate } if predicate.zones == [Zone::Graveyard] => {
            predicate
        }
        _ => return false,
    };
    predicate.zones == [Zone::Graveyard]
        && predicate
            .types_all
            .iter()
            .all(|t| !matches!(t, CardType::Instant | CardType::Sorcery))
        && predicate
            .types_any
            .iter()
            .all(|t| !matches!(t, CardType::Instant | CardType::Sorcery))
}

fn parse_card_type_name(name: &str) -> LoweringResult<CardType> {
    card_type_from_name(name).ok_or_else(|| err(format!("unsupported card type `{name}`")))
}

/// Returns the sole unambiguous `CardType` required by a single graveyard target,
/// or `None` if the target accepts multiple or unspecified card types.
fn infer_unambiguous_target_card_type(target: &TargetRequirement) -> Option<CardType> {
    let predicate = match target {
        TargetRequirement::OwnGraveyard { predicate, .. }
        | TargetRequirement::AnyGraveyard { predicate, .. } => predicate,
        TargetRequirement::Object { predicate } if predicate.zones == [Zone::Graveyard] => {
            predicate
        }
        _ => return None,
    };
    if predicate.types_all.len() == 1 {
        return Some(predicate.types_all[0]);
    }
    if predicate.types_all.is_empty() && predicate.types_any.len() == 1 {
        return Some(predicate.types_any[0]);
    }
    None
}

fn parse_library_position(value: &Value, op: &str) -> LoweringResult<LibraryPosition> {
    match value {
        Value::String(s) if s == "top" => Ok(LibraryPosition::Top),
        Value::String(s) if s == "bottom" => Ok(LibraryPosition::Bottom),
        Value::Number(n) => {
            let ordinal = n
                .as_u64()
                .ok_or_else(|| err(format!("`{op}` library position must be an integer")))?;
            if (2..=4).contains(&ordinal) {
                Ok(LibraryPosition::FromTop(ordinal as usize))
            } else {
                Err(err(format!(
                    "`{op}` library ordinal position `{ordinal}` is outside supported range 2..=4"
                )))
            }
        }
        _ => Err(err(format!(
            "`{op}` requires library position `top`, `bottom`, or integer 2..=4"
        ))),
    }
}

fn graveyard_all_predicate() -> ObjectPredicate {
    ObjectPredicate {
        zones: vec![Zone::Graveyard],
        ..ObjectPredicate::default()
    }
}

/// Returns an exact fail-closed gap message for known wave-5 `reanimate` fields that
/// lack an existing `Operation::*` representation.
fn reanimate_known_gap(map: &Map<String, Value>) -> Option<&'static str> {
    if map.contains_key("followup") {
        return Some(
            "`reanimate` with `followup` requires missing modifier/delayed-trigger wrapper on Operation::Reanimate",
        );
    }
    if map.contains_key("attachment_return") || map.contains_key("attached_death_reattachment_version")
    {
        return Some(
            "`reanimate` with attachment return requires missing attachment-departure return variant",
        );
    }
    if map.contains_key("combat_departure_v1") {
        return Some(
            "`reanimate` with `combat_departure_v1` requires missing combat-departure reanimate variant",
        );
    }
    if map.contains_key("death_enchantment_return_version") {
        return Some(
            "`reanimate` with `death_enchantment_return_version` requires missing return-as-enchantment flag on Operation::Reanimate",
        );
    }
    if map.contains_key("expected_zone_change_counter")
        || map.get("card").and_then(Value::as_str) == Some("$context.card")
    {
        return Some(
            "`reanimate` with `$context.card` / `expected_zone_change_counter` requires missing context-card LKI binding on Operation::Reanimate",
        );
    }
    if map.contains_key("reanimation_subtype_counters") {
        return Some(
            "`reanimate` with `reanimation_subtype_counters` requires missing subtype-conditional entry counter operand",
        );
    }
    if map.contains_key("reanimation_entry_color") || map.contains_key("reanimation_entry_subtype") {
        return Some(
            "`reanimate` with entry color/subtype grant requires missing characteristic grant field on Operation::Reanimate",
        );
    }
    if map.contains_key("reanimation_flying_angel_warrior") {
        return Some(
            "`reanimate` with `reanimation_flying_angel_warrior` requires missing entry flying/Angel/Warrior grant on Operation::Reanimate",
        );
    }
    if map.contains_key("keyword_counter_choice") {
        return Some(
            "`reanimate` with `keyword_counter_choice` requires missing keyword-counter choice operand on Operation::Reanimate",
        );
    }
    if map.contains_key("own_graveyard_experience_threshold") {
        return Some(
            "`reanimate` with `own_graveyard_experience_threshold` requires missing experience-counter threshold condition on Operation::Reanimate",
        );
    }
    if map.contains_key("death_source_return_target_version") {
        return Some(
            "`reanimate` with `death_source_return_target_version` requires missing source-death exile + target reanimate sequence",
        );
    }
    if map.get("selection").and_then(Value::as_str) == Some("controller_graveyard_top_creature") {
        return Some(
            "`reanimate` with `controller_graveyard_top_creature` requires missing ordered graveyard-top creature selection variant",
        );
    }
    if map.contains_key("death_battlefield_arrivals")
        || map.contains_key("enchanted_departure_arrivals")
        || map.contains_key("granted_death_role_arrivals")
        || map.contains_key("granted_self_death_arrivals")
        || map.contains_key("sacrificed_public_arrivals")
        || map.contains_key("revival_death_arrivals")
        || map.contains_key("death_equipment_arrivals")
        || map.contains_key("death_equipment_return_version")
        || map.contains_key("opponent_committed_graveyard_arrivals")
        || map.contains_key("counterless_death_stun_return_version")
        || map.contains_key("sacrifice_return_version")
    {
        return Some(
            "`reanimate` with arrival-batch context requires missing batch arrival return variant",
        );
    }
    if map.contains_key("transformed_entry") {
        return Some(
            "`reanimate` with `transformed_entry` requires missing transformed-entry flag on Operation::Reanimate",
        );
    }
    if map.contains_key("returned_creature_toughness_life") {
        return Some(
            "`reanimate` with `returned_creature_toughness_life` requires missing toughness-life follow-up on Operation::Reanimate",
        );
    }
    if map
        .get("card")
        .and_then(Value::as_str)
        .is_some_and(|s| s.starts_with("$target_group."))
    {
        return Some(
            "`reanimate` with `$target_group.*` binding requires named target-group slot resolution",
        );
    }
    if map.get("controller").and_then(Value::as_str) == Some("$target.owner.0") {
        return Some(
            "`reanimate` with controller `$target.owner.0` requires missing target-owner controller field on Operation::Reanimate/ReanimateTargets",
        );
    }
    None
}

// ============================================================================
// Public `OPCODE_TABLE` handlers (exact `lowering::instructions::Handler` shape)
// ============================================================================

/// Closed lowering handler for `"reanimate"`.
///
/// Extends existing `instructions::lower_reanimate` coverage for:
/// - Schema-v6 admitted battlefield triggered/activated sources (basic 4-key form)
/// - `entry_counter` schema version 3 when the single graveyard target unambiguously
///   proves the single `required_type` needed by `EntryCounterOperand`
/// - `entry_counter` schema version 6 with explicit `required_entry_type`
///
/// Fails closed with exact gap messages for all unrepresented wave-5 shapes.
pub fn lower_reanimate(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if let Some(gap) = reanimate_known_gap(map) {
        return Err(err(gap));
    }

    if ctx.schema_version < 4 || targets.len() != 1 {
        return Err(err(
            "reanimate requires a V4+ resolving source and one graveyard target",
        ));
    }

    let spell = is_spell_source(ctx);
    let battlefield_admitted = ctx.schema_version >= 6 && is_battlefield_admitted_source(ctx);
    let hand_activated_admitted = ctx.schema_version >= 6 && is_hand_activated_source(ctx);
    if !spell && !battlefield_admitted && !hand_activated_admitted {
        let zone = ctx
            .current_ability
            .map(|ab| ab.active_zone.as_str())
            .unwrap_or("<none>");
        return Err(err(format!(
            "reanimate from active_zone `{zone}` is not admitted (requires stack spell, V6 battlefield ability, or V6 hand activated ability)"
        )));
    }

    if !is_graveyard_target(&targets[0]) {
        return Err(err("reanimate requires a single graveyard target"));
    }
    if matches!(&targets[0], TargetRequirement::Object { .. })
        && !is_non_spell_graveyard_target(&targets[0])
    {
        return Err(err(
            "reanimate with Object graveyard target requires a non-instant/non-sorcery predicate",
        ));
    }

    if map.contains_key("entry_counter") {
        require_exact_keys(
            map,
            &[
                "op",
                "card",
                "controller",
                "entry_counter",
                "schema_version",
                "source",
                "tapped",
            ],
            "reanimate",
        )?;
        if require_str(map, "card", "reanimate")? != "$target.0"
            || require_str(map, "controller", "reanimate")? != "$controller"
            || require_str(map, "source", "reanimate")? != "$stack"
        {
            return Err(err(
                "reanimate entry_counter requires card `$target.0`, controller `$controller`, and source `$stack`",
            ));
        }
        let tapped = require_bool(map, "tapped", "reanimate")?;
        let ec_schema = map
            .get("schema_version")
            .and_then(Value::as_u64)
            .ok_or_else(|| err("reanimate entry_counter requires integer `schema_version`"))?;
        let ec = map
            .get("entry_counter")
            .and_then(Value::as_object)
            .ok_or_else(|| err("reanimate `entry_counter` must be an object"))?;

        let entry_counter = match ec_schema {
            6 => {
                if !ctx.has_capability(CAP_REANIMATE_CONDITIONAL_ENTRY_COUNTERS) {
                    return Err(err(
                        "reanimation entry counter v6 lacks its exact selected result",
                    ));
                }
                require_exact_keys(
                    ec,
                    &["amount", "counter_name", "required_entry_type"],
                    "reanimate.entry_counter",
                )?;
                let kind = lower_counter_kind(
                    require_str(ec, "counter_name", "reanimate.entry_counter")?,
                    ctx.schema_version,
                )?;
                let count = require_positive_u32(ec, "amount", "reanimate.entry_counter")?;
                let required_type = parse_card_type_name(require_str(
                    ec,
                    "required_entry_type",
                    "reanimate.entry_counter",
                )?)?;
                EntryCounterOperand {
                    kind,
                    count,
                    required_type,
                }
            }
            3 => {
                if !ctx.has_capability(CAP_REANIMATE_ENTRY_COUNTERS)
                    || !ctx.has_capability(CAP_REANIMATE_FIXED_TARGET)
                {
                    return Err(err(
                        "reanimate entry_counter v3 requires `zone.reanimate.entry_counters` and `zone.reanimate.fixed_target`",
                    ));
                }
                require_exact_keys(ec, &["amount", "counter_name"], "reanimate.entry_counter")?;
                let required_type = infer_unambiguous_target_card_type(&targets[0]).ok_or_else(
                    || {
                        err(
                            "reanimate entry_counter v3 omits `required_entry_type` and target does not prove a single card type for EntryCounterOperand.required_type",
                        )
                    },
                )?;
                let kind = lower_counter_kind(
                    require_str(ec, "counter_name", "reanimate.entry_counter")?,
                    ctx.schema_version,
                )?;
                let count = require_positive_u32(ec, "amount", "reanimate.entry_counter")?;
                EntryCounterOperand {
                    kind,
                    count,
                    required_type,
                }
            }
            other => {
                return Err(err(format!(
                    "reanimate entry_counter schema_version `{other}` is unsupported (expected 3 or 6)"
                )));
            }
        };

        if tapped || !spell || !matches!(targets, [TargetRequirement::OwnGraveyard { .. }]) {
            if ctx.schema_version < 6 {
                return Err(err(
                    "reanimate entry_counter with tapped=true, non-spell source, or non-own-graveyard target requires schema version 6+",
                ));
            }
            return Ok(Operation::ReanimateTargets {
                targets: vec![0],
                tapped,
                entry_counter: Some(entry_counter),
            });
        }
        return Ok(Operation::Reanimate {
            target: 0,
            entry_counter: Some(entry_counter),
        });
    }

    require_exact_keys(map, &["op", "card", "controller", "tapped"], "reanimate")?;
    let tapped = require_bool(map, "tapped", "reanimate")?;
    if require_str(map, "card", "reanimate")? != "$target.0"
        || require_str(map, "controller", "reanimate")? != "$controller"
        || !ctx.has_capability(CAP_REANIMATE_FIXED_TARGET)
    {
        return Err(err(
            "reanimate lacks its exact bound `$target.0`, `$controller`, or `zone.reanimate.fixed_target` capability",
        ));
    }

    if tapped || !spell || !matches!(targets, [TargetRequirement::OwnGraveyard { .. }]) {
        if ctx.schema_version < 6 {
            return Err(err(
                "reanimate with tapped=true or non-own-graveyard target requires schema version 6+",
            ));
        }
        return Ok(Operation::ReanimateTargets {
            targets: vec![0],
            tapped,
            entry_counter: None,
        });
    }

    Ok(Operation::Reanimate {
        target: 0,
        entry_counter: None,
    })
}

/// Closed lowering handler for `"return_from_graveyard"`.
///
/// Lowers targeted hand, library, and battlefield returns onto existing
/// `Operation::ReturnToHand`, `Operation::MoveToOwnerLibrary`, and `Operation::Reanimate*`.
/// Fails closed on untargeted/random/choice selections and unsupported destinations.
pub fn lower_return_from_graveyard(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    const ALLOWED: &[&str] = &["op", "card", "destination", "position", "controller", "tapped"];
    for key in map.keys() {
        if !ALLOWED.contains(&key.as_str()) {
            return Err(err(format!(
                "unsupported field `{key}` in `return_from_graveyard`"
            )));
        }
    }

    if require_str(map, "card", "return_from_graveyard")? != "$target.0" {
        return Err(err(
            "`return_from_graveyard` requires `card` to be `$target.0`",
        ));
    }
    if targets.len() != 1 || !is_graveyard_target(&targets[0]) {
        return Err(err(
            "`return_from_graveyard` requires a single graveyard target",
        ));
    }

    let destination = map
        .get("destination")
        .and_then(Value::as_str)
        .unwrap_or("hand");

    match destination {
        "hand" => {
            if map.contains_key("position")
                || map.contains_key("controller")
                || map.contains_key("tapped")
            {
                return Err(err(
                    "`return_from_graveyard` to `hand` must not specify `position`, `controller`, or `tapped`",
                ));
            }
            if ctx.schema_version < 3 {
                return Err(err(
                    "`return_from_graveyard` to `hand` requires schema version 3+",
                ));
            }
            if !matches!(targets[0], TargetRequirement::OwnGraveyard { .. })
                && ctx.schema_version < 6
            {
                return Err(err(
                    "`return_from_graveyard` to `hand` with non-own-graveyard target requires schema version 6+",
                ));
            }
            Ok(Operation::ReturnToHand { target: 0 })
        }
        "library" => {
            if map.contains_key("controller") || map.contains_key("tapped") {
                return Err(err(
                    "`return_from_graveyard` to `library` must not specify `controller` or `tapped`",
                ));
            }
            let pos_val = map.get("position").ok_or_else(|| {
                err("`return_from_graveyard` to `library` requires `position`")
            })?;
            let position = parse_library_position(pos_val, "return_from_graveyard")?;
            Ok(Operation::MoveToOwnerLibrary {
                target: 0,
                position,
            })
        }
        "battlefield" => {
            if map.contains_key("position") {
                return Err(err(
                    "`return_from_graveyard` to `battlefield` must not specify `position`",
                ));
            }
            if ctx.schema_version < 4 {
                return Err(err(
                    "`return_from_graveyard` to `battlefield` requires schema version 4+",
                ));
            }
            if let Some(ctrl) = map.get("controller") {
                if ctrl.as_str() != Some("$controller") {
                    return Err(err(
                        "`return_from_graveyard` to `battlefield` requires `controller` to be `$controller`",
                    ));
                }
            }
            if !ctx.has_capability(CAP_REANIMATE_FIXED_TARGET) {
                return Err(err(
                    "`return_from_graveyard` to `battlefield` requires capability `zone.reanimate.fixed_target`",
                ));
            }
            let tapped = match map.get("tapped") {
                Some(v) => v.as_bool().ok_or_else(|| {
                    err("`return_from_graveyard` field `tapped` must be a boolean")
                })?,
                None => false,
            };
            if tapped
                || !is_spell_source(ctx)
                || !matches!(targets, [TargetRequirement::OwnGraveyard { .. }])
            {
                if ctx.schema_version < 6 {
                    return Err(err(
                        "`return_from_graveyard` with tapped=true or non-own-graveyard target requires schema version 6+",
                    ));
                }
                Ok(Operation::ReanimateTargets {
                    targets: vec![0],
                    tapped,
                    entry_counter: None,
                })
            } else {
                Ok(Operation::Reanimate {
                    target: 0,
                    entry_counter: None,
                })
            }
        }
        other => Err(err(format!(
            "`return_from_graveyard` does not support destination `{other}`"
        ))),
    }
}

/// Closed lowering handler for `"exile_graveyard"`.
///
/// Lowers whole-graveyard exiles onto `Operation::MovePublicZoneSet`.
pub fn lower_exile_graveyard(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 6 {
        return Err(err("`exile_graveyard` requires schema version 6+"));
    }
    const ALLOWED: &[&str] = &["op", "scope", "players", "player"];
    for key in map.keys() {
        if !ALLOWED.contains(&key.as_str()) {
            return Err(err(format!(
                "unsupported field `{key}` in `exile_graveyard`"
            )));
        }
    }

    let raw_scope = map
        .get("scope")
        .or_else(|| map.get("players"))
        .or_else(|| map.get("player"))
        .and_then(Value::as_str)
        .ok_or_else(|| {
            err("`exile_graveyard` requires string `scope`, `players`, or `player` field")
        })?;

    match raw_scope {
        "opponents" => {
            if !targets.is_empty() {
                return Err(err(
                    "`exile_graveyard` with scope `opponents` must not declare targets",
                ));
            }
            Ok(Operation::MovePublicZoneSet {
                selection: PublicZoneSelection::OpponentsGraveyardsToExile,
            })
        }
        "all" => {
            if !targets.is_empty() {
                return Err(err(
                    "`exile_graveyard` with scope `all` must not declare targets",
                ));
            }
            Ok(Operation::MovePublicZoneSet {
                selection: PublicZoneSelection::Filtered {
                    origin: Zone::Graveyard,
                    destination: Zone::Exile,
                    axis: PublicZoneRelationAxis::Owner,
                    scope: PublicZoneSeatScope::Any,
                    exclude_source: false,
                    predicate: graveyard_all_predicate(),
                },
            })
        }
        "controller" | "$controller" => {
            if !targets.is_empty() {
                return Err(err(
                    "`exile_graveyard` with scope `controller` must not declare targets",
                ));
            }
            Ok(Operation::MovePublicZoneSet {
                selection: PublicZoneSelection::Filtered {
                    origin: Zone::Graveyard,
                    destination: Zone::Exile,
                    axis: PublicZoneRelationAxis::Owner,
                    scope: PublicZoneSeatScope::Actor,
                    exclude_source: false,
                    predicate: graveyard_all_predicate(),
                },
            })
        }
        "$target.0" => {
            if targets.len() != 1 || !is_player_target(&targets[0]) {
                return Err(err(
                    "`exile_graveyard` with `$target.0` requires a single player target",
                ));
            }
            Ok(Operation::MovePublicZoneSet {
                selection: PublicZoneSelection::Filtered {
                    origin: Zone::Graveyard,
                    destination: Zone::Exile,
                    axis: PublicZoneRelationAxis::Owner,
                    scope: PublicZoneSeatScope::TargetPlayer { slot: 0 },
                    exclude_source: false,
                    predicate: graveyard_all_predicate(),
                },
            })
        }
        other => Err(err(format!(
            "`exile_graveyard` does not support scope `{other}`"
        ))),
    }
}

/// Closed lowering handler for `"exile_from_graveyard"`.
///
/// Lowers targeted single/multi graveyard card exiles onto `Operation::Exile` /
/// `Operation::ExileTargets`. Fails closed on untargeted filters or extra fields.
pub fn lower_exile_from_graveyard(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 4 {
        return Err(err("`exile_from_graveyard` requires schema version 4+"));
    }

    if map.contains_key("cards") {
        require_exact_keys(map, &["op", "cards"], "exile_from_graveyard")?;
        if require_str(map, "cards", "exile_from_graveyard")? != "$targets" {
            return Err(err(
                "`exile_from_graveyard` requires `cards` to be `$targets`",
            ));
        }
        if targets.is_empty() || !targets.iter().all(is_graveyard_target) {
            return Err(err(
                "`exile_from_graveyard` with `$targets` requires one or more graveyard targets",
            ));
        }
        if ctx.schema_version < 6 {
            return Err(err(
                "`exile_from_graveyard` multi-target form requires schema version 6+",
            ));
        }
        return Ok(Operation::ExileTargets {
            targets: (0..targets.len() as u8).collect(),
        });
    }

    require_exact_keys(map, &["op", "card"], "exile_from_graveyard")?;
    if require_str(map, "card", "exile_from_graveyard")? != "$target.0" {
        return Err(err(
            "`exile_from_graveyard` requires `card` to be `$target.0`",
        ));
    }
    if targets.len() != 1 || !is_graveyard_target(&targets[0]) {
        return Err(err(
            "`exile_from_graveyard` requires a single graveyard target",
        ));
    }
    Ok(Operation::Exile { target: 0 })
}

/// Closed lowering handler for `"mill_and_return"`.
///
/// Lowers only the exact pre-targeted 2-step sequence
/// (`mill` controller N + `return_to_hand` `$target.0`).
/// Fails closed on milled-batch selection/filter shapes (no milled-batch binding in `Operation::*`).
pub fn lower_mill_and_return(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if map.contains_key("filter")
        || map.contains_key("predicate")
        || map.contains_key("select")
        || map.contains_key("return_from_milled")
    {
        return Err(err(
            "`mill_and_return` selecting from milled cards requires missing milled-batch binding in Operation::*",
        ));
    }
    if ctx.schema_version < 3 {
        return Err(err("`mill_and_return` requires schema version 3+"));
    }
    require_exact_keys(map, &["op", "player", "count", "card"], "mill_and_return")?;
    if require_str(map, "player", "mill_and_return")? != "$controller" {
        return Err(err(
            "`mill_and_return` requires `player` to be `$controller`",
        ));
    }
    if require_str(map, "card", "mill_and_return")? != "$target.0" {
        return Err(err(
            "`mill_and_return` requires pre-targeted `card: \"$target.0\"` (milled-card choice is unrepresented)",
        ));
    }
    if targets.len() != 1 || !matches!(targets[0], TargetRequirement::OwnGraveyard { .. }) {
        return Err(err(
            "`mill_and_return` requires a single own-graveyard target",
        ));
    }
    let count_u32 = require_positive_u32(map, "count", "mill_and_return")?;
    let count = u16::try_from(count_u32)
        .map_err(|_| err("`mill_and_return` field `count` exceeds u16 range"))?;

    Ok(Operation::Sequence {
        body: vec![
            Operation::Library {
                instruction: LibraryInstruction::Mill {
                    count,
                    player: MillPlayer::Controller,
                },
            },
            Operation::ReturnToHand { target: 0 },
        ],
    })
}

/// Fail-closed handler for `"shuffle_graveyard_into_library"`.
///
/// `PublicZoneSelection::Filtered` only validates destinations `Hand`, `Exile`,
/// and `Command` (rejecting `Zone::Library`), and `LibraryInstruction` has no
/// graveyard-to-library shuffle variant. Always fails closed with exact gap message.
pub fn lower_shuffle_graveyard_into_library(
    _ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    _targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    let scope = map
        .get("scope")
        .or_else(|| map.get("players"))
        .or_else(|| map.get("player"))
        .and_then(Value::as_str)
        .unwrap_or("<unspecified>");
    Err(err(format!(
        "`shuffle_graveyard_into_library` (scope `{scope}`) requires missing variant: PublicZoneSelection::Filtered rejects destination Zone::Library (only hand/exile/command are valid) and LibraryInstruction has no graveyard-to-library shuffle variant"
    )))
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::game::artifacts::instruction::CounterKind;
    use crate::game::lowering::input::{AbilityIR, CardProgram, CardRecord, FaceIR};
    use serde_json::json;

    fn make_ctx(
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
            effects: vec![],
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
            mana_cost: Some("{1}{B}".to_string()),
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

    fn as_map(v: &Value) -> &Map<String, Value> {
        v.as_object().expect("test JSON must be an object")
    }

    fn own_gy_creature() -> TargetRequirement {
        TargetRequirement::OwnGraveyard {
            predicate: ObjectPredicate {
                zones: vec![Zone::Graveyard],
                types_all: vec![CardType::Creature],
                ..ObjectPredicate::default()
            },
            maximum_mana_value: None,
        }
    }

    fn own_gy_any() -> TargetRequirement {
        TargetRequirement::OwnGraveyard {
            predicate: ObjectPredicate {
                zones: vec![Zone::Graveyard],
                ..ObjectPredicate::default()
            },
            maximum_mana_value: None,
        }
    }

    fn any_gy_creature() -> TargetRequirement {
        TargetRequirement::AnyGraveyard {
            predicate: ObjectPredicate {
                zones: vec![Zone::Graveyard],
                types_all: vec![CardType::Creature],
                ..ObjectPredicate::default()
            },
            maximum_mana_value: None,
        }
    }

    #[test]
    fn reanimate_lowers_basic_and_entry_counter_v3_and_v6() {
        let (rec, prog) = make_ctx("resolve", "stack", vec![CAP_REANIMATE_FIXED_TARGET]);
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base.for_ability(&prog.abilities[0]).unwrap().for_instruction(0);
        let mut derivs = Vec::new();

        let basic = json!({
            "op": "reanimate",
            "card": "$target.0",
            "controller": "$controller",
            "tapped": false,
        });
        assert_eq!(
            lower_reanimate(&ctx, as_map(&basic), &[own_gy_creature()], &mut derivs).unwrap(),
            Operation::Reanimate {
                target: 0,
                entry_counter: None,
            }
        );

        assert_eq!(
            lower_reanimate(&ctx, as_map(&basic), &[any_gy_creature()], &mut derivs).unwrap(),
            Operation::ReanimateTargets {
                targets: vec![0],
                tapped: false,
                entry_counter: None,
            }
        );

        // v3 entry_counter with unambiguous creature target (Evil Reawakened shape)
        let (ec_rec, ec_prog) = make_ctx(
            "resolve",
            "stack",
            vec![CAP_REANIMATE_FIXED_TARGET, CAP_REANIMATE_ENTRY_COUNTERS],
        );
        let ec_base = LoweringContext::new(&ec_rec, &ec_prog, 6);
        let ec_ctx = ec_base
            .for_ability(&ec_prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        let ec_v3 = json!({
            "op": "reanimate",
            "card": "$target.0",
            "controller": "$controller",
            "entry_counter": { "amount": 2, "counter_name": "+1/+1" },
            "schema_version": 3,
            "source": "$stack",
            "tapped": false,
        });
        assert_eq!(
            lower_reanimate(&ec_ctx, as_map(&ec_v3), &[own_gy_creature()], &mut derivs).unwrap(),
            Operation::Reanimate {
                target: 0,
                entry_counter: Some(EntryCounterOperand {
                    kind: CounterKind::PlusOnePlusOne,
                    count: 2,
                    required_type: CardType::Creature,
                }),
            }
        );

        // Fails closed if target does not prove a single card type
        let err_ambig = lower_reanimate(&ec_ctx, as_map(&ec_v3), &[own_gy_any()], &mut derivs)
            .unwrap_err();
        assert!(err_ambig.message.contains("EntryCounterOperand.required_type"));
    }

    #[test]
    fn reanimate_lowers_battlefield_and_tapped_entry_counters_w7() {
        let mut derivs = Vec::new();

        // v6 entry_counter on a battlefield-admitted triggered ability (e.g. creature.attacks)
        // lowers faithfully to ReanimateTargets with tapped + entry_counter preserved.
        let (bf_v6_rec, bf_v6_prog) = make_ctx(
            "creature.attacks",
            "battlefield",
            vec![
                CAP_REANIMATE_FIXED_TARGET,
                CAP_REANIMATE_CONDITIONAL_ENTRY_COUNTERS,
            ],
        );
        let bf_v6_base = LoweringContext::new(&bf_v6_rec, &bf_v6_prog, 6);
        let bf_v6_ctx = bf_v6_base
            .for_ability(&bf_v6_prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        let ec_v6_tapped = json!({
            "op": "reanimate",
            "card": "$target.0",
            "controller": "$controller",
            "entry_counter": {
                "amount": 1,
                "counter_name": "+1/+1",
                "required_entry_type": "creature",
            },
            "schema_version": 6,
            "source": "$stack",
            "tapped": true,
        });
        assert_eq!(
            lower_reanimate(
                &bf_v6_ctx,
                as_map(&ec_v6_tapped),
                &[own_gy_creature()],
                &mut derivs,
            )
            .unwrap(),
            Operation::ReanimateTargets {
                targets: vec![0],
                tapped: true,
                entry_counter: Some(EntryCounterOperand {
                    kind: CounterKind::PlusOnePlusOne,
                    count: 1,
                    required_type: CardType::Creature,
                }),
            }
        );

        // v6 entry_counter still fails closed without its capability.
        let (nocap_rec, nocap_prog) = make_ctx(
            "creature.attacks",
            "battlefield",
            vec![CAP_REANIMATE_FIXED_TARGET],
        );
        let nocap_base = LoweringContext::new(&nocap_rec, &nocap_prog, 6);
        let nocap_ctx = nocap_base
            .for_ability(&nocap_prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        assert!(
            lower_reanimate(
                &nocap_ctx,
                as_map(&ec_v6_tapped),
                &[own_gy_creature()],
                &mut derivs,
            )
            .unwrap_err()
            .message
            .contains("reanimation entry counter v6")
        );

        // v3 entry_counter on a battlefield-admitted triggered ability (e.g. permanent.enter.self)
        let (bf_v3_rec, bf_v3_prog) = make_ctx(
            "permanent.enter.self",
            "battlefield",
            vec![CAP_REANIMATE_FIXED_TARGET, CAP_REANIMATE_ENTRY_COUNTERS],
        );
        let bf_v3_base = LoweringContext::new(&bf_v3_rec, &bf_v3_prog, 6);
        let bf_v3_ctx = bf_v3_base
            .for_ability(&bf_v3_prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        let ec_v3_bf = json!({
            "op": "reanimate",
            "card": "$target.0",
            "controller": "$controller",
            "entry_counter": { "amount": 2, "counter_name": "+1/+1" },
            "schema_version": 3,
            "source": "$stack",
            "tapped": false,
        });
        assert_eq!(
            lower_reanimate(
                &bf_v3_ctx,
                as_map(&ec_v3_bf),
                &[own_gy_creature()],
                &mut derivs,
            )
            .unwrap(),
            Operation::ReanimateTargets {
                targets: vec![0],
                tapped: false,
                entry_counter: Some(EntryCounterOperand {
                    kind: CounterKind::PlusOnePlusOne,
                    count: 2,
                    required_type: CardType::Creature,
                }),
            }
        );

        // controller "$target.owner.0" (Kenrith / Bilbo shape) fails closed with exact gap message.
        let owner_ctrl = json!({
            "op": "reanimate",
            "card": "$target.0",
            "controller": "$target.owner.0",
            "tapped": false,
        });
        assert!(
            lower_reanimate(
                &bf_v3_ctx,
                as_map(&owner_ctrl),
                &[any_gy_creature()],
                &mut derivs,
            )
            .unwrap_err()
            .message
            .contains("$target.owner.0")
        );
    }

    #[test]
    fn reanimate_fails_closed_on_known_wave5_gaps() {
        let (rec, prog) = make_ctx("resolve", "stack", vec![CAP_REANIMATE_FIXED_TARGET]);
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base.for_ability(&prog.abilities[0]).unwrap().for_instruction(0);
        let mut derivs = Vec::new();

        let followup = json!({
            "op": "reanimate",
            "card": "$target.0",
            "controller": "$controller",
            "followup": { "departure": "exile", "end_step": "next" },
            "schema_version": 4,
            "tapped": false,
        });
        assert!(lower_reanimate(&ctx, as_map(&followup), &[own_gy_creature()], &mut derivs)
            .unwrap_err()
            .message
            .contains("followup"));

        let context_card = json!({
            "op": "reanimate",
            "card": "$context.card",
            "controller": "$context.owner",
            "entry_counter": null,
            "expected_zone_change_counter": "$context.card_zone_change_counter",
            "schema_version": 2,
            "source": "$stack",
            "tapped": false,
        });
        assert!(lower_reanimate(&ctx, as_map(&context_card), &[], &mut derivs)
            .unwrap_err()
            .message
            .contains("$context.card"));

        let subtype_grant = json!({
            "op": "reanimate",
            "card": "$target.0",
            "controller": "$controller",
            "reanimation_entry_color": "B",
            "reanimation_entry_subtype": "zombie",
            "schema_version": 25,
            "tapped": false,
        });
        assert!(lower_reanimate(&ctx, as_map(&subtype_grant), &[any_gy_creature()], &mut derivs)
            .unwrap_err()
            .message
            .contains("color/subtype"));
    }

    #[test]
    fn return_from_graveyard_and_exile_helpers_lower_closed_shapes() {
        let (rec, prog) = make_ctx("resolve", "stack", vec![CAP_REANIMATE_FIXED_TARGET]);
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base.for_ability(&prog.abilities[0]).unwrap().for_instruction(0);
        let mut derivs = Vec::new();

        // return_from_graveyard -> hand / library / battlefield
        let r_hand = json!({ "op": "return_from_graveyard", "card": "$target.0" });
        assert_eq!(
            lower_return_from_graveyard(&ctx, as_map(&r_hand), &[own_gy_creature()], &mut derivs)
                .unwrap(),
            Operation::ReturnToHand { target: 0 }
        );
        let r_lib = json!({
            "op": "return_from_graveyard",
            "card": "$target.0",
            "destination": "library",
            "position": "top",
        });
        assert_eq!(
            lower_return_from_graveyard(&ctx, as_map(&r_lib), &[own_gy_creature()], &mut derivs)
                .unwrap(),
            Operation::MoveToOwnerLibrary {
                target: 0,
                position: LibraryPosition::Top,
            }
        );
        let r_bf = json!({
            "op": "return_from_graveyard",
            "card": "$target.0",
            "destination": "battlefield",
            "tapped": false,
        });
        assert_eq!(
            lower_return_from_graveyard(&ctx, as_map(&r_bf), &[own_gy_creature()], &mut derivs)
                .unwrap(),
            Operation::Reanimate {
                target: 0,
                entry_counter: None,
            }
        );

        // exile_graveyard
        let ex_opp = json!({ "op": "exile_graveyard", "scope": "opponents" });
        assert_eq!(
            lower_exile_graveyard(&ctx, as_map(&ex_opp), &[], &mut derivs).unwrap(),
            Operation::MovePublicZoneSet {
                selection: PublicZoneSelection::OpponentsGraveyardsToExile,
            }
        );
        let ex_target = json!({ "op": "exile_graveyard", "player": "$target.0" });
        let op = lower_exile_graveyard(
            &ctx,
            as_map(&ex_target),
            &[TargetRequirement::Player],
            &mut derivs,
        )
        .unwrap();
        assert!(op.validate().is_ok());

        // exile_from_graveyard
        let ex_one = json!({ "op": "exile_from_graveyard", "card": "$target.0" });
        assert_eq!(
            lower_exile_from_graveyard(&ctx, as_map(&ex_one), &[any_gy_creature()], &mut derivs)
                .unwrap(),
            Operation::Exile { target: 0 }
        );
        let ex_many = json!({ "op": "exile_from_graveyard", "cards": "$targets" });
        assert_eq!(
            lower_exile_from_graveyard(
                &ctx,
                as_map(&ex_many),
                &[own_gy_creature(), any_gy_creature()],
                &mut derivs
            )
            .unwrap(),
            Operation::ExileTargets {
                targets: vec![0, 1],
            }
        );
    }

    #[test]
    fn mill_and_return_and_shuffle_gy_enforce_exact_contracts() {
        let (rec, prog) = make_ctx("resolve", "stack", vec![]);
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base.for_ability(&prog.abilities[0]).unwrap().for_instruction(0);
        let mut derivs = Vec::new();

        let pretargeted = json!({
            "op": "mill_and_return",
            "player": "$controller",
            "count": 3,
            "card": "$target.0",
        });
        assert_eq!(
            lower_mill_and_return(&ctx, as_map(&pretargeted), &[own_gy_creature()], &mut derivs)
                .unwrap(),
            Operation::Sequence {
                body: vec![
                    Operation::Library {
                        instruction: LibraryInstruction::Mill {
                            count: 3,
                            player: MillPlayer::Controller,
                        },
                    },
                    Operation::ReturnToHand { target: 0 },
                ],
            }
        );

        let milled_choice = json!({
            "op": "mill_and_return",
            "player": "$controller",
            "count": 4,
            "filter": { "types_any": ["creature"] },
        });
        assert!(
            lower_mill_and_return(&ctx, as_map(&milled_choice), &[], &mut derivs)
                .unwrap_err()
                .message
                .contains("milled-batch binding")
        );

        let shuffle = json!({ "op": "shuffle_graveyard_into_library", "player": "$controller" });
        assert!(
            lower_shuffle_graveyard_into_library(&ctx, as_map(&shuffle), &[], &mut derivs)
                .unwrap_err()
                .message
                .contains("Zone::Library")
        );
    }

    #[test]
    fn graveyard_object_targets_and_admission_guards_w7q() {
        let (rec, prog) = make_ctx("resolve", "stack", vec![CAP_REANIMATE_FIXED_TARGET]);
        let base_v6 = LoweringContext::new(&rec, &prog, 6);
        let ctx_v6 = base_v6.for_ability(&prog.abilities[0]).unwrap().for_instruction(0);
        let base_v4 = LoweringContext::new(&rec, &prog, 4);
        let ctx_v4 = base_v4.for_ability(&prog.abilities[0]).unwrap().for_instruction(0);
        let mut derivs = Vec::new();

        let obj_gy_creature = TargetRequirement::Object {
            predicate: ObjectPredicate {
                zones: vec![Zone::Graveyard],
                types_all: vec![CardType::Creature],
                ..ObjectPredicate::default()
            },
        };
        let obj_gy_instant = TargetRequirement::Object {
            predicate: ObjectPredicate {
                zones: vec![Zone::Graveyard],
                types_all: vec![CardType::Instant],
                ..ObjectPredicate::default()
            },
        };

        // Accept: Object[Graveyard, Creature] reanimates via ReanimateTargets on v6+.
        let basic = json!({
            "op": "reanimate",
            "card": "$target.0",
            "controller": "$controller",
            "tapped": false,
        });
        assert_eq!(
            lower_reanimate(&ctx_v6, as_map(&basic), &[obj_gy_creature.clone()], &mut derivs)
                .unwrap(),
            Operation::ReanimateTargets {
                targets: vec![0],
                tapped: false,
                entry_counter: None,
            }
        );

        // Adjacent reject: Object[Graveyard, Instant] is not a permanent graveyard target.
        assert!(
            lower_reanimate(&ctx_v6, as_map(&basic), &[obj_gy_instant], &mut derivs)
                .unwrap_err()
                .message
                .contains("non-instant/non-sorcery")
        );

        // Accept: Object[Graveyard, Creature] works for return_from_graveyard (hand) and exile_from_graveyard on v6+.
        let r_hand = json!({ "op": "return_from_graveyard", "card": "$target.0" });
        assert_eq!(
            lower_return_from_graveyard(
                &ctx_v6,
                as_map(&r_hand),
                &[obj_gy_creature.clone()],
                &mut derivs
            )
            .unwrap(),
            Operation::ReturnToHand { target: 0 }
        );
        // Adjacent reject: return_from_graveyard to hand with AnyGraveyard/Object[Graveyard] rejects on v4.
        assert!(
            lower_return_from_graveyard(
                &ctx_v4,
                as_map(&r_hand),
                &[obj_gy_creature.clone()],
                &mut derivs
            )
            .unwrap_err()
            .message
            .contains("schema version 6+")
        );
        let ex_one = json!({ "op": "exile_from_graveyard", "card": "$target.0" });
        assert_eq!(
            lower_exile_from_graveyard(
                &ctx_v6,
                as_map(&ex_one),
                &[obj_gy_creature],
                &mut derivs
            )
            .unwrap(),
            Operation::Exile { target: 0 }
        );

        // Adjacent reject: exile_graveyard $target.0 rejects TargetController (only Player/OpponentPlayer admitted).
        let ex_target = json!({ "op": "exile_graveyard", "player": "$target.0" });
        assert!(
            lower_exile_graveyard(
                &ctx_v6,
                as_map(&ex_target),
                &[TargetRequirement::TargetController],
                &mut derivs
            )
            .unwrap_err()
            .message
            .contains("single player target")
        );

        // Adjacent reject: newly listed rare corpus keys fail closed cleanly.
        let transformed = json!({
            "op": "reanimate",
            "card": "$target.0",
            "controller": "$controller",
            "transformed_entry": true,
            "tapped": false,
        });
        assert!(
            lower_reanimate(&ctx_v6, as_map(&transformed), &[own_gy_creature()], &mut derivs)
                .unwrap_err()
                .message
                .contains("transformed_entry")
        );
        let toughness_life = json!({
            "op": "reanimate",
            "card": "$target.0",
            "controller": "$controller",
            "returned_creature_toughness_life": true,
            "tapped": false,
        });
        assert!(
            lower_reanimate(&ctx_v6, as_map(&toughness_life), &[own_gy_creature()], &mut derivs)
                .unwrap_err()
                .message
                .contains("returned_creature_toughness_life")
        );
    }

    #[test]
    fn reanimate_admits_v6_hand_activated_source_w8() {
        let mut derivs = Vec::new();
        let own_gy_land = TargetRequirement::OwnGraveyard {
            predicate: ObjectPredicate {
                zones: vec![Zone::Graveyard],
                types_all: vec![CardType::Land],
                ..ObjectPredicate::default()
            },
            maximum_mana_value: None,
        };
        let basic_tapped = json!({
            "op": "reanimate",
            "card": "$target.0",
            "controller": "$controller",
            "tapped": true,
        });

        // Accept: V6 hand activated ability (Altanak, the Thrice-Called shape).
        let (hand_rec, hand_prog) =
            make_ctx("activate", "hand", vec![CAP_REANIMATE_FIXED_TARGET]);
        let hand_base_v6 = LoweringContext::new(&hand_rec, &hand_prog, 6);
        let hand_ctx_v6 = hand_base_v6
            .for_ability(&hand_prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        assert_eq!(
            lower_reanimate(&hand_ctx_v6, as_map(&basic_tapped), &[own_gy_land.clone()], &mut derivs)
                .unwrap(),
            Operation::ReanimateTargets {
                targets: vec![0],
                tapped: true,
                entry_counter: None,
            }
        );

        // Adjacent reject: V4 hand activated ability is not admitted.
        let hand_base_v4 = LoweringContext::new(&hand_rec, &hand_prog, 4);
        let hand_ctx_v4 = hand_base_v4
            .for_ability(&hand_prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        assert!(
            lower_reanimate(&hand_ctx_v4, as_map(&basic_tapped), &[own_gy_land.clone()], &mut derivs)
                .unwrap_err()
                .message
                .contains("V6 hand activated ability")
        );

        // Adjacent reject: non-activate event from hand (e.g. triggered) is not admitted.
        let (trig_rec, trig_prog) =
            make_ctx("step.begin", "hand", vec![CAP_REANIMATE_FIXED_TARGET]);
        let trig_base = LoweringContext::new(&trig_rec, &trig_prog, 6);
        let trig_ctx = trig_base
            .for_ability(&trig_prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        assert!(
            lower_reanimate(&trig_ctx, as_map(&basic_tapped), &[own_gy_land], &mut derivs)
                .unwrap_err()
                .message
                .contains("V6 hand activated ability")
        );
    }
}
