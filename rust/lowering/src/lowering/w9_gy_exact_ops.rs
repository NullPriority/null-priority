//! Standalone closed lowering handlers for exact high-volume Wave 5 graveyard opcodes (Wave 9).
//!
//! Covers all eight requested corpus opcodes using existing `_np_rules_native::game::artifacts::*`
//! variants only (zero mirror structs, zero silent fallbacks, zero card-name dispatch):
//!
//! | Opcode | Corpus occ | Wave 5 blocked | Current mapping / status |
//! |---|---:|---:|---|
//! | `return_graveyard_card_to_owner_hand` | 405 (364 non-mirror) | 80 cards (81 occ) | `Operation::ReturnToHand { target: 0 }` on V3+ `OwnGraveyard`, and V6+ `AnyGraveyard` / `Object { zones: [Graveyard] }` (matching `effects/admission.rs`); fails closed on `$context.card`/LKI (36), `$target_group.*` (4), and subtype followups (2) |
//! | `return_graveyard_targets_to_owner_hand` | 87 (76 non-mirror) | 56 cards (57 occ) | `Operation::ReturnToHand { target: 0 }` when `targets.len() == 1`, and V6+ `Operation::ReturnToHandTargets { targets: 0..count }` for `2..=4` (matching `effects/admission.rs`); fails closed on `cast_x_effect_amount` (7), `max > 4` (1, All Suns' Dawn), and `$target_group.*` (1) |
//! | `exile_public_graveyard_card` | 90 (83 non-mirror) | 52 cards (56 occ) | `Operation::Exile { target: 0 }` on `Object { zones: [Graveyard] }` (V4+ spell, V6+ admitted battlefield) and V6+ `AnyGraveyard`/`OwnGraveyard` (matching `effects/admission.rs`); fails closed on `$source.graveyard_object` (1), linked-exile/clue/spell pairs (3), unadmitted events/zones, and pre-V6 non-object GY targets |
//! | `exile_public_graveyard_targets` | 64 (57 non-mirror) | 46 occ | `Operation::Exile { target: 0 }` (single slot) or V6+ `Operation::ExileTargets { targets }` (`2..=4` slots) on `Object { zones: [Graveyard] }` or V6+ `AnyGraveyard`/`OwnGraveyard` with admitted spell (V4+) / battlefield (V6+) sources; fails closed on `followup` (7 + 1 with `owner_seat`), `cast_x_effect_amount` (4), linked-exile mana/activation bindings (3), `$target_group.*` (1), and unadmitted events/zones |
//! | `choose_own_graveyard_return` | 27 | 21 cards (22 occ) | Fail-closed with exact per-shape gap messages (untargeted own-GY choice return, MV/total-MV budget, excluded/alternate subtype, committed count, opponent/defender GY choice) |
//! | `recycle_graveyards_into_libraries` | 32 | 29 occ | `Operation::RecycleGraveyardsIntoLibraries` (V6+) for `sv` 1, 2 (`include_hand`), 3 (`include_source`), 4 (`random_bottom`), 5 (`arrival_owner` via `ContextPlayer`), and 7 (`return_owned_commanders`); fails closed on `sv` 6 (`nonland_and_gain_life`) until moved-count life gain is emitted alongside |
//! | `return_random_graveyard_cards` | 11 | 10 occ | Fail-closed with exact per-shape gap messages (no RNG-seeded random graveyard selection `Operation` variant; validates `actor`, `count`, `selection`) |
//! | `choose_target_player_graveyard_exile` | 6 | 6 occ | Fail-closed with exact per-shape gap messages (`MovePublicZoneSet` exiles *all* matching GY cards, not one player-chosen card; also covers `result` followup and `graveyard_play_pair`) |
//!
//! ## Wiring snippet (`lowering/mod.rs`)
//!
//! ```ignore
//! pub mod w9_gy_exact_ops;
//! ```
//!
//! ## Wiring snippet (`lowering/instructions.rs` `OPCODE_TABLE`)
//!
//! Every public handler below has the exact `lowering::instructions::Handler` signature:
//!
//! ```ignore
//! ("return_graveyard_card_to_owner_hand", super::w9_gy_exact_ops::lower_return_graveyard_card_to_owner_hand),
//! ("return_graveyard_targets_to_owner_hand", super::w9_gy_exact_ops::lower_return_graveyard_targets_to_owner_hand),
//! ("exile_public_graveyard_card", super::w9_gy_exact_ops::lower_exile_public_graveyard_card),
//! ("exile_public_graveyard_targets", super::w9_gy_exact_ops::lower_exile_public_graveyard_targets),
//! ("choose_own_graveyard_return", super::w9_gy_exact_ops::lower_choose_own_graveyard_return),
//! ("recycle_graveyards_into_libraries", super::w9_gy_exact_ops::lower_recycle_graveyards_into_libraries),
//! ("return_random_graveyard_cards", super::w9_gy_exact_ops::lower_return_random_graveyard_cards),
//! ("choose_target_player_graveyard_exile", super::w9_gy_exact_ops::lower_choose_target_player_graveyard_exile),
//! ```
//!
//! ## Follow-on `effects/admission.rs` notes (not edited here)
//!
//! - `effects/admission.rs::operation_target_is_supported` already accepts
//!   `TargetRequirement::Object { zones: [Graveyard] }` (and battlefield permanents), plus at
//!   `schema_version >= 6` `TargetRequirement::AnyGraveyard { .. } | TargetRequirement::OwnGraveyard { .. }`,
//!   for both `Operation::Exile { .. }` and `Operation::ExileTargets { .. }`.
//! - `operation_target_is_supported` already accepts `TargetRequirement::OwnGraveyard { .. }`,
//!   plus at `schema_version >= 6` `TargetRequirement::AnyGraveyard { .. }` and
//!   `TargetRequirement::Object { zones: [Graveyard] }`, for `Operation::ReturnToHand { .. }`.
//!   `validate_ordered_leaf` still rejects `Operation::ReturnToHand` inside `Operation::Sequence`.
//! - `Operation::ReturnToHandTargets { targets: Vec<u8> }` already exists and is admitted at
//!   `schema_version >= 6` (1..=4 unique slots, `OwnGraveyard` / `AnyGraveyard` / `Object { zones: [Graveyard] }`).
//!   `effects/admission/ordered_leaves.rs::validate_ordered_leaf` still does not list `ReturnToHand`,
//!   `ReturnToHandTargets`, `Exile`, or `ExileTargets` inside `Sequence`/`Conditional`.
//! - Note on `exile_public_graveyard_card`: `lower_exile_public_graveyard_card` here replaces the
//!   narrower spell/self-entry check in `lowering/instructions.rs` so it matches the full
//!   `effects/admission.rs::graveyard_exile_allowed` allowlist for V6+ cards.

use serde_json::{Map, Value};

use _np_rules_native::game::artifacts::TokenDefinition;
use _np_rules_native::game::artifacts::action_targets::TargetRequirement;
use _np_rules_native::game::artifacts::instruction::{
    Operation, RecipientRef, RecycleLibraryPlacement,
};
use _np_rules_native::game::state::Zone;

use super::context::{LoweringContext, LoweringResult, err, str_field, is_spell_source};

fn require_exact_keys(map: &Map<String, Value>, expected: &[&str], op: &str) -> LoweringResult<()> {
    let mut unexpected = false;
    for key in map.keys() {
        if !expected.contains(&key.as_str()) {
            unexpected = true;
            break;
        }
    }
    let mut missing = false;
    for &key in expected {
        if !map.contains_key(key) {
            missing = true;
            break;
        }
    }
    if unexpected || missing {
        let mut got: Vec<&str> = map.keys().map(String::as_str).collect();
        got.sort_unstable();
        return Err(err(format!(
            "`{op}` has unexpected instruction fields: got {got:?}, expected {expected:?}"
        )));
    }
    Ok(())
}

fn require_str<'a>(map: &'a Map<String, Value>, key: &str, op: &str) -> LoweringResult<&'a str> {
    str_field(map, key).ok_or_else(|| err(format!("`{op}` requires string field `{key}`")))
}

fn require_positive_u32(map: &Map<String, Value>, key: &str, op: &str) -> LoweringResult<u32> {
    let raw = map
        .get(key)
        .and_then(Value::as_u64)
        .ok_or_else(|| err(format!("`{op}` requires positive integer field `{key}`")))?;
    if raw == 0 {
        return Err(err(format!("`{op}` field `{key}` must be positive")));
    }
    u32::try_from(raw).map_err(|_| err(format!("`{op}` field `{key}` exceeds u32 range")))
}

fn require_schema_version_u64(map: &Map<String, Value>, op: &str) -> LoweringResult<u64> {
    map.get("schema_version")
        .and_then(Value::as_u64)
        .ok_or_else(|| err(format!("`{op}` requires integer field `schema_version`")))
}

/// Matches `effects/admission.rs::graveyard_exile_allowed` for schema-v6+ non-spell abilities.
fn is_admitted_gy_exile_nonspell_source(ctx: &LoweringContext<'_>) -> bool {
    let Some(ab) = ctx.current_ability else {
        return false;
    };
    if ab.active_zone != "battlefield" {
        return false;
    }
    matches!(
        ab.event.as_str(),
        "activate"
            | "permanent.enter.self"
            | "creature.attacks"
            | "permanent.tap"
            | "creature.dies.self"
            | "permanent.graveyard.self"
            | "permanent.leave.self"
    )
}

fn is_graveyard_object_target(target: &TargetRequirement) -> bool {
    matches!(
        target,
        TargetRequirement::Object { predicate } if predicate.zones == [Zone::Graveyard]
    )
}

/// Matches `effects/admission.rs::operation_target_is_supported` for `Operation::Exile` /
/// `Operation::ExileTargets` graveyard targets.
fn is_admitted_gy_exile_target(ctx: &LoweringContext<'_>, target: &TargetRequirement) -> bool {
    is_graveyard_object_target(target)
        || (ctx.schema_version >= 6
            && matches!(
                target,
                TargetRequirement::OwnGraveyard { .. } | TargetRequirement::AnyGraveyard { .. }
            ))
}

/// Matches `effects/admission.rs::operation_target_is_supported` for `Operation::ReturnToHand`
/// graveyard targets.
fn is_admitted_gy_return_target(ctx: &LoweringContext<'_>, target: &TargetRequirement) -> bool {
    matches!(target, TargetRequirement::OwnGraveyard { .. })
        || (ctx.schema_version >= 6
            && (matches!(target, TargetRequirement::AnyGraveyard { .. })
                || is_graveyard_object_target(target)))
}

fn is_player_target(target: &TargetRequirement) -> bool {
    matches!(
        target,
        TargetRequirement::Player
            | TargetRequirement::OpponentPlayer
            | TargetRequirement::TargetController
    )
}

fn is_cast_x_amount_descriptor(value: &Value) -> bool {
    value.as_object().is_some_and(|obj| {
        obj.get("schema_version").and_then(Value::as_u64) == Some(1)
            && obj.get("kind").and_then(Value::as_str) == Some("cast_x_effect_amount")
    })
}

/// Strict `schema_version = 2` parser for `"return_graveyard_card_to_owner_hand"` with
/// `$context.card` LKI binding (CR 400.7).
///
/// Validates exact keys `["op", "card", "expected_zone_change_counter", "schema_version"]`
/// and exact values:
/// - `op == "return_graveyard_card_to_owner_hand"`
/// - `schema_version == 2`
/// - `card == "$context.card"`
/// - `expected_zone_change_counter == "$context.card_zone_change_counter"`
///
/// Returns `(require_graveyard, expected_zone_change_counter)` = `(true, true)` for
/// `Operation::ReturnContextCardLkiToOwnerHand`.
pub fn parse_return_context_card_lki_v2(map: &Map<String, Value>) -> LoweringResult<(bool, bool)> {
    const OP: &str = "return_graveyard_card_to_owner_hand";
    require_exact_keys(
        map,
        &[
            "op",
            "card",
            "expected_zone_change_counter",
            "schema_version",
        ],
        OP,
    )?;
    let op = require_str(map, "op", OP)?;
    if op != OP {
        return Err(err(format!(
            "`{OP}` unexpected `op` value `{op}` (expected `{OP}`)"
        )));
    }
    let sv = require_schema_version_u64(map, OP)?;
    if sv != 2 {
        return Err(err(format!(
            "`{OP}` unsupported schema_version `{sv}` (expected 2 for context-card LKI binding)"
        )));
    }
    let card = require_str(map, "card", OP)?;
    if card != "$context.card" {
        return Err(err(format!(
            "`{OP}` unsupported card binding `{card}` (expected `$context.card`)"
        )));
    }
    let zcc = require_str(map, "expected_zone_change_counter", OP)?;
    if zcc != "$context.card_zone_change_counter" {
        return Err(err(format!(
            "`{OP}` unsupported `expected_zone_change_counter` binding `{zcc}` (expected `$context.card_zone_change_counter`)"
        )));
    }
    Ok((true, true))
}

/// Closed lowerer for `"return_graveyard_card_to_owner_hand"` (405 corpus occ / 364 non-mirror).
///
/// Admits:
/// - `{"op", "card": "$target.0"}` and `{"op", "card": "$target.0", "schema_version": 3}` on:
///   - V3+ with `[TargetRequirement::OwnGraveyard { .. }]`, or
///   - V6+ with `[TargetRequirement::AnyGraveyard { .. }]` /
///     `[TargetRequirement::Object { predicate }]` where `predicate.zones == [Zone::Graveyard]`
///   -> `Operation::ReturnToHand { target: 0 }` (matching `effects/admission.rs`).
///
/// Fails closed with exact gap messages on:
/// - pre-V6 `AnyGraveyard` / `Object { zones: [Graveyard] }` targets,
/// - `{"op", "card": "$context.card", "expected_zone_change_counter", "schema_version": 2}` (36 occ, LKI binding gap),
/// - `$target_group.*` bindings (4 occ),
/// - `graveyard_return_subtype_draw` (1 occ) and `subtype_gy_return_power_life` (1 occ).
pub fn lower_return_graveyard_card_to_owner_hand(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    const OP: &str = "return_graveyard_card_to_owner_hand";

    if map.contains_key("graveyard_return_subtype_draw") {
        return Err(err(
            "`return_graveyard_card_to_owner_hand` with `graveyard_return_subtype_draw` requires missing conditional subtype-draw followup on Operation::ReturnToHand",
        ));
    }
    if map.contains_key("subtype_gy_return_power_life") {
        return Err(err(
            "`return_graveyard_card_to_owner_hand` with `subtype_gy_return_power_life` requires missing returned-card power life-gain followup on Operation::ReturnToHand",
        ));
    }
    if map.contains_key("expected_zone_change_counter") {
        let (require_graveyard, expected_zone_change_counter) =
            parse_return_context_card_lki_v2(map)?;
        if ctx.schema_version < 6 {
            return Err(err(format!(
                "`{OP}` schema_version=2 context-card LKI binding requires schema-v6+ (got v{})",
                ctx.schema_version
            )));
        }
        if !targets.is_empty() {
            return Err(err(format!(
                "`{OP}` schema_version=2 context-card LKI binding must not declare announced targets"
            )));
        }
        return Ok(Operation::ReturnContextCardLkiToOwnerHand {
            require_graveyard,
            expected_zone_change_counter,
        });
    }

    if map.contains_key("schema_version") {
        require_exact_keys(map, &["op", "card", "schema_version"], OP)?;
        let sv = require_schema_version_u64(map, OP)?;
        if sv != 3 {
            return Err(err(format!(
                "`{OP}` unsupported schema_version `{sv}` (expected 3 for targeted owner-hand return)"
            )));
        }
    } else {
        require_exact_keys(map, &["op", "card"], OP)?;
    }

    let card = require_str(map, "card", OP)?;
    if card.starts_with("$target_group.") {
        return Err(err(format!(
            "`{OP}` card binding `{card}` requires missing `$target_group.*` to flat-slot mapping"
        )));
    }
    if card != "$target.0" {
        return Err(err(format!(
            "`{OP}` unsupported card binding `{card}` (expected `$target.0`)"
        )));
    }
    if ctx.schema_version < 3 {
        return Err(err(format!(
            "`{OP}` requires schema-v3+ (got v{})",
            ctx.schema_version
        )));
    }
    match targets {
        [target] if is_admitted_gy_return_target(ctx, target) => {
            Ok(Operation::ReturnToHand { target: 0 })
        }
        [TargetRequirement::AnyGraveyard { .. }] => Err(err(format!(
            "`{OP}` with `AnyGraveyard` requires schema-v6+ (got v{})",
            ctx.schema_version
        ))),
        [target] if is_graveyard_object_target(target) => Err(err(format!(
            "`{OP}` with `Object {{ zones: [Graveyard] }}` requires schema-v6+ (got v{})",
            ctx.schema_version
        ))),
        _ => Err(err(
            "`return_graveyard_card_to_owner_hand` requires exactly one admitted graveyard target slot",
        )),
    }
}

/// Closed lowerer for `"return_graveyard_targets_to_owner_hand"` (87 corpus occ / 76 non-mirror).
///
/// Admits:
/// - `{"op", "cards": "$targets", "maximum_targets": N}` (integer `N >= 1`) when `targets` has
///   exactly one admitted graveyard slot (V3+ `OwnGraveyard`, or V6+ `AnyGraveyard` /
///   `Object { zones: [Graveyard] }`) -> `Operation::ReturnToHand { target: 0 }`.
///
/// Fails closed with exact gap messages on:
/// - `announced_target_count` / `cast_x_effect_amount` variable target count (7 occ),
/// - `$target_group.*` group bindings (1 occ),
/// - `count` in `2..=4` at schema-v6+ -> `Operation::ReturnToHandTargets { targets: 0..count }`,
/// - multi-slot targets with `count > 4` or pre-V6 fail closed,
/// - pre-V6 `AnyGraveyard` / `Object { zones: [Graveyard] }` targets,
/// - empty `targets` (unlowered `up_to` / `count` group target set) or `targets.len() > maximum_targets`.
pub fn lower_return_graveyard_targets_to_owner_hand(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    const OP: &str = "return_graveyard_targets_to_owner_hand";

    if map.contains_key("announced_target_count")
        || map
            .get("maximum_targets")
            .is_some_and(is_cast_x_amount_descriptor)
    {
        return Err(err(
            "`return_graveyard_targets_to_owner_hand` with `announced_target_count` / `cast_x_effect_amount` requires missing variable-X `Operation::ReturnToHandTargets` variant",
        ));
    }

    require_exact_keys(map, &["op", "cards", "maximum_targets"], OP)?;
    let cards = require_str(map, "cards", OP)?;
    let max_targets = require_positive_u32(map, "maximum_targets", OP)?;

    if cards.starts_with("$target_group.") {
        return Err(err(format!(
            "`{OP}` cards binding `{cards}` requires missing `$target_group.*` group target lowering"
        )));
    }
    if cards != "$targets" {
        return Err(err(format!(
            "`{OP}` unsupported cards binding `{cards}` (expected `\"$targets\"`)"
        )));
    }
    if ctx.schema_version < 3 {
        return Err(err(format!(
            "`{OP}` requires schema-v3+ (got v{})",
            ctx.schema_version
        )));
    }
    if targets.is_empty() {
        return Err(err(format!(
            "`{OP}` (maximum_targets={max_targets}) has no flat target slots (group/up_to graveyard target set requires missing `Operation::ReturnToHandTargets` / `TargetSet`)"
        )));
    }
    let count = targets.len();
    if count as u32 > max_targets {
        return Err(err(format!(
            "`{OP}` target count {count} exceeds `maximum_targets` {max_targets}"
        )));
    }
    if !targets.iter().all(|t| is_admitted_gy_return_target(ctx, t)) {
        if targets.iter().any(|t| {
            matches!(t, TargetRequirement::AnyGraveyard { .. }) || is_graveyard_object_target(t)
        }) {
            return Err(err(format!(
                "`{OP}` with `AnyGraveyard` or `Object {{ zones: [Graveyard] }}` requires schema-v6+ (got v{})",
                ctx.schema_version
            )));
        }
        return Err(err(format!(
            "`{OP}` requires exclusively admitted graveyard target slots"
        )));
    }
    if count == 1 {
        return Ok(Operation::ReturnToHand { target: 0 });
    }
    if ctx.schema_version >= 6 && (2..=4).contains(&count) {
        return Ok(Operation::ReturnToHandTargets {
            targets: (0..count as u8).collect(),
        });
    }
    Err(err(format!(
        "`{OP}` with {count} graveyard target slots at schema v{} fails closed (requires schema-v6+ and 2..=4 targets for `Operation::ReturnToHandTargets {{ targets: Vec<u8> }}`)",
        ctx.schema_version
    )))
}

/// Closed lowerer for `"exile_public_graveyard_card"` (90 corpus occ / 83 non-mirror).
///
/// Admits `{"op", "card": "$target.0"}` with one admitted graveyard target ->
/// `Operation::Exile { target: 0 }` when:
/// - `TargetRequirement::Object { predicate }` (`predicate.zones == [Zone::Graveyard]`) on a
///   resolving spell (`resolve @ stack`, V4+) or admitted battlefield source (V6+), OR
/// - `TargetRequirement::OwnGraveyard` / `TargetRequirement::AnyGraveyard` at V6+ on a resolving
///   spell or admitted battlefield source matching `effects/admission.rs::graveyard_exile_allowed`
///   (`activate`, `permanent.enter.self`, `creature.attacks`, `permanent.tap`, `creature.dies.self`,
///   `permanent.graveyard.self`, `permanent.leave.self`).
///
/// Fails closed with exact gap messages on:
/// - `linked_clue_copy_version` / `ability_pair` (1 occ, Lazav clue-copy linked exile),
/// - `linked_self_activation_binding` (1 occ, Patchwork Crawler linked activation exile),
/// - `spell_pair` (1 occ, Izzet Chemister linked free-cast exile),
/// - non-`$target.0` card bindings (e.g. `$source.graveyard_object`),
/// - pre-V6 `OwnGraveyard`/`AnyGraveyard` targets,
/// - unadmitted source event/zone or pre-V6 non-spell sources.
pub fn lower_exile_public_graveyard_card(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    const OP: &str = "exile_public_graveyard_card";

    if map.contains_key("linked_clue_copy_version") || map.contains_key("ability_pair") {
        return Err(err(
            "`exile_public_graveyard_card` with `linked_clue_copy_version` / `ability_pair` requires missing clue-copy linked-exile binding",
        ));
    }
    if map.contains_key("linked_self_activation_binding") {
        return Err(err(
            "`exile_public_graveyard_card` with `linked_self_activation_binding` requires missing self-granted-activation linked-exile binding",
        ));
    }
    if map.contains_key("spell_pair") {
        return Err(err(
            "`exile_public_graveyard_card` with `spell_pair` requires missing linked free-cast exile binding",
        ));
    }

    require_exact_keys(map, &["op", "card"], OP)?;
    let card = require_str(map, "card", OP)?;
    if card != "$target.0" {
        return Err(err(format!(
            "`{OP}` unsupported card binding `{card}` (expected `\"$target.0\"`; `Operation::Exile` requires a flat target slot)"
        )));
    }
    match targets {
        [target] if is_admitted_gy_exile_target(ctx, target) => {}
        [TargetRequirement::OwnGraveyard { .. } | TargetRequirement::AnyGraveyard { .. }] => {
            return Err(err(format!(
                "`{OP}` with `OwnGraveyard`/`AnyGraveyard` requires schema-v6+ (got v{})",
                ctx.schema_version
            )));
        }
        _ => {
            return Err(err(format!(
                "`{OP}` requires one graveyard card target (`Object {{ zones: [Graveyard] }}`, or v6+ `OwnGraveyard`/`AnyGraveyard`)"
            )));
        }
    }
    if ctx.schema_version >= 4 && is_spell_source(ctx) {
        return Ok(Operation::Exile { target: 0 });
    }
    if ctx.schema_version >= 6 && is_admitted_gy_exile_nonspell_source(ctx) {
        return Ok(Operation::Exile { target: 0 });
    }
    let (ev, zone) = ctx.current_ability.map_or(("<none>", "<none>"), |ab| {
        (ab.event.as_str(), ab.active_zone.as_str())
    });
    Err(err(format!(
        "`{OP}` lacks a supported spell (v4+) or admitted battlefield source (v6+: activate/ETB-self/attacks/tap/dies-self/leave-self); got ({ev}, {zone}) at schema v{}",
        ctx.schema_version
    )))
}

/// Closed lowerer for `"exile_public_graveyard_targets"` (64 corpus occ / 57 non-mirror).
///
/// Admits `{"op", "cards": "$targets", "maximum_targets": N}` (integer `N >= 1`) when
/// `1 <= targets.len() <= N`, all target slots are admitted graveyard targets (`Object { zones:
/// [Graveyard] }`, or V6+ `OwnGraveyard`/`AnyGraveyard`), and the source is an admitted spell
/// (V4+) or battlefield ability (V6+, matching `effects/admission.rs::graveyard_exile_allowed`):
/// - Single slot -> `Operation::Exile { target: 0 }`.
/// - Multiple slots (`2..=4`) at V6+ -> `Operation::ExileTargets { targets }` (enforces
///   `Operation::requires_v6()` and `effects/admission.rs`'s 4-slot `multi_target_limit` cap).
///
/// Fails closed with exact gap messages on:
/// - pre-V6 `OwnGraveyard`/`AnyGraveyard` target slots,
/// - pre-V6 multi-slot `ExileTargets` or `targets.len() > 4`,
/// - unadmitted source event/zone or pre-V6 non-spell sources,
/// - `followup` descriptors (7 occ: `gain_one_per_creature`, `create_source_copy`, `create_one_food`,
///   `create_one_clue`, `drain_two_once`, `counters_and_life_from_partition`),
/// - `linked_graveyard_mana_pair` / `linked_graveyard_mana_source` (2 occ, Pit of Offerings),
/// - `linked_activation_binding` / `linked_activation_pair` (1 occ, Hazel's Brewmaster),
/// - `owner_seat` (1 occ, Froghemoth),
/// - `announced_target_count` / `cast_x_effect_amount` / `$context.amount` `maximum_targets` (3 occ),
/// - `$target_group.*` bindings (1 occ),
/// - empty `targets` (e.g. unlowered `same_owner` / `up_to` group target set) or `targets.len() > maximum_targets`.
pub fn lower_exile_public_graveyard_targets(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    const OP: &str = "exile_public_graveyard_targets";

    if let Some(followup) = map.get("followup") {
        let outcome = followup
            .as_object()
            .and_then(|o| o.get("outcome"))
            .and_then(Value::as_str)
            .unwrap_or("<unspecified>");
        return Err(err(format!(
            "`{OP}` with `followup` (outcome `{outcome}`) requires missing post-exile conditional/partition followup wrapper on `Operation::ExileTargets`"
        )));
    }
    if map.contains_key("linked_graveyard_mana_pair")
        || map.contains_key("linked_graveyard_mana_source")
    {
        return Err(err(
            "`exile_public_graveyard_targets` with `linked_graveyard_mana_pair` requires missing linked-exile mana-color binding on `Operation::ExileTargets`",
        ));
    }
    if map.contains_key("linked_activation_binding") || map.contains_key("linked_activation_pair") {
        return Err(err(
            "`exile_public_graveyard_targets` with `linked_activation_binding` requires missing linked-exile activation-grant binding on `Operation::ExileTargets`",
        ));
    }
    if map.contains_key("owner_seat") {
        return Err(err(
            "`exile_public_graveyard_targets` with `owner_seat` requires missing `$context.target` owner-seat binding on graveyard target set",
        ));
    }
    if map.contains_key("announced_target_count")
        || map
            .get("maximum_targets")
            .is_some_and(is_cast_x_amount_descriptor)
        || map.get("maximum_targets").and_then(Value::as_str) == Some("$context.amount")
    {
        return Err(err(
            "`exile_public_graveyard_targets` with variable `maximum_targets` (`announced_target_count` / `cast_x_effect_amount` / `$context.amount`) requires missing dynamic-count `Operation::ExileTargets` / `TargetSet` support",
        ));
    }

    require_exact_keys(map, &["op", "cards", "maximum_targets"], OP)?;
    let cards = require_str(map, "cards", OP)?;
    let max_targets = require_positive_u32(map, "maximum_targets", OP)?;

    if cards.starts_with("$target_group.") {
        return Err(err(format!(
            "`{OP}` cards binding `{cards}` requires missing `$target_group.*` group target lowering"
        )));
    }
    if cards != "$targets" {
        return Err(err(format!(
            "`{OP}` unsupported cards binding `{cards}` (expected `\"$targets\"`)"
        )));
    }
    if ctx.schema_version < 4 {
        return Err(err(format!(
            "`{OP}` requires schema-v4+ (got v{})",
            ctx.schema_version
        )));
    }
    if targets.is_empty() {
        return Err(err(format!(
            "`{OP}` (maximum_targets={max_targets}) has no flat target slots (group/`same_owner`/`up_to` graveyard target set requires missing target-group lowering)"
        )));
    }
    if targets.len() as u32 > max_targets {
        return Err(err(format!(
            "`{OP}` target count {} exceeds `maximum_targets` {max_targets}",
            targets.len()
        )));
    }
    if !targets.iter().all(|t| is_admitted_gy_exile_target(ctx, t)) {
        if targets.iter().any(|t| {
            matches!(
                t,
                TargetRequirement::OwnGraveyard { .. } | TargetRequirement::AnyGraveyard { .. }
            )
        }) {
            return Err(err(format!(
                "`{OP}` with `OwnGraveyard`/`AnyGraveyard` requires schema-v6+ (got v{})",
                ctx.schema_version
            )));
        }
        return Err(err(format!(
            "`{OP}` requires exclusively graveyard card target slots (`Object {{ zones: [Graveyard] }}`, or v6+ `OwnGraveyard`/`AnyGraveyard`)"
        )));
    }
    if !(is_spell_source(ctx)
        || (ctx.schema_version >= 6 && is_admitted_gy_exile_nonspell_source(ctx)))
    {
        let (ev, zone) = ctx.current_ability.map_or(("<none>", "<none>"), |ab| {
            (ab.event.as_str(), ab.active_zone.as_str())
        });
        return Err(err(format!(
            "`{OP}` lacks an admitted spell (v4+) or battlefield source (v6+: activate/ETB-self/attacks/tap/dies-self/leave-self); got ({ev}, {zone}) at schema v{}",
            ctx.schema_version
        )));
    }
    if targets.len() == 1 {
        return Ok(Operation::Exile { target: 0 });
    }
    if ctx.schema_version < 6 {
        return Err(err(format!(
            "`{OP}` with {} target slots requires schema-v6+ (`Operation::ExileTargets` requires v6; got v{})",
            targets.len(),
            ctx.schema_version
        )));
    }
    if targets.len() > 4 {
        return Err(err(format!(
            "`{OP}` with {} target slots exceeds `effects/admission.rs` 4-slot `Operation::ExileTargets` limit",
            targets.len()
        )));
    }

    let mut slots = Vec::with_capacity(targets.len());
    for index in 0..targets.len() {
        let slot = u8::try_from(index)
            .map_err(|_| err(format!("`{OP}` target slot index {index} exceeds u8 range")))?;
        slots.push(slot);
    }
    Ok(Operation::ExileTargets { targets: slots })
}

/// Closed fail-closed lowerer for `"choose_own_graveyard_return"` (27 corpus occ, 22 blocked).
///
/// No existing `Operation` variant models an untargeted player choice from a graveyard to return
/// cards to hand or battlefield (`Operation::ReturnToHand` and `Operation::Reanimate` require a
/// pre-declared target slot, and `LibrarySelection` has no post-mill graveyard choice variant).
/// Reports the exact corpus sub-shape gap for every observed variant.
pub fn lower_choose_own_graveyard_return(
    _ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    _targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    const OP: &str = "choose_own_graveyard_return";

    if map.contains_key("opponent_hand_return") {
        require_exact_keys(map, &["op", "player", "opponent_hand_return"], OP)?;
        let _player = require_str(map, "player", OP)?;
        let _mode = require_str(map, "opponent_hand_return", OP)?;
        return Err(err(
            "`choose_own_graveyard_return` with `opponent_hand_return` requires missing opponent-chosen graveyard-to-hand return variant",
        ));
    }
    if map.contains_key("defender")
        || map.contains_key("defender_chosen")
        || map.contains_key("graveyard_owner")
    {
        return Err(err(
            "`choose_own_graveyard_return` with `defender` / `graveyard_owner` requires missing defender-scoped graveyard choice return variant",
        ));
    }

    require_exact_keys(map, &["op", "player", "selection"], OP)?;
    let player = require_str(map, "player", OP)?;
    if player != "$controller" {
        return Err(err(format!(
            "`{OP}` unsupported player binding `{player}` (expected `\"$controller\"`)"
        )));
    }
    let selection = map
        .get("selection")
        .and_then(Value::as_object)
        .ok_or_else(|| err(format!("`{OP}` requires object field `selection`")))?;

    if selection.contains_key("total_mana_value_max") {
        return Err(err(
            "`choose_own_graveyard_return` with `total_mana_value_max` requires missing total-mana-value-budgeted graveyard return choice variant",
        ));
    }
    if selection.contains_key("mana_value_max") {
        return Err(err(
            "`choose_own_graveyard_return` with `mana_value_max` requires missing mana-value-bounded untargeted own-graveyard return choice variant",
        ));
    }
    if selection.contains_key("excluded_creature_subtype") {
        return Err(err(
            "`choose_own_graveyard_return` with `excluded_creature_subtype` requires missing subtype-excluded untargeted own-graveyard return choice variant",
        ));
    }
    if selection.contains_key("alternate_subtype") {
        return Err(err(
            "`choose_own_graveyard_return` with `alternate_subtype` requires missing alternate-subtype untargeted own-graveyard return choice variant",
        ));
    }
    if selection.contains_key("committed_count") {
        return Err(err(
            "`choose_own_graveyard_return` with `committed_count` requires missing dynamic-count untargeted own-graveyard return choice variant",
        ));
    }
    if selection.contains_key("excluded_object_ids") {
        return Err(err(
            "`choose_own_graveyard_return` with `excluded_object_ids` requires missing excluded-object untargeted own-graveyard return choice variant",
        ));
    }

    let sv = selection
        .get("schema_version")
        .and_then(Value::as_u64)
        .ok_or_else(|| {
            err(format!(
                "`{OP}` selection requires integer `schema_version`"
            ))
        })?;
    let types_desc = selection
        .get("types_any")
        .and_then(Value::as_array)
        .map(|arr| {
            arr.iter()
                .filter_map(Value::as_str)
                .collect::<Vec<_>>()
                .join("|")
        })
        .unwrap_or_else(|| "<unspecified>".to_string());

    Err(err(format!(
        "`{OP}` (selection schema_version={sv}, types_any=[{types_desc}]) requires missing untargeted own-graveyard choice return variant (`Operation::Reanimate` / `Operation::ReturnToHand` require a pre-declared target slot)"
    )))
}

/// Closed lowerer for `"recycle_graveyards_into_libraries"` (32 corpus occ, 29 blocked).
///
/// Lowers schema versions 1..=5 and 7 onto `Operation::RecycleGraveyardsIntoLibraries` (V6+):
/// - `sv = 1`: plain graveyard shuffle (`controller`, `target_player`, `all_players`)
/// - `sv = 2`: `include_hand: true` (`controller`, `all_players`)
/// - `sv = 3`: `include_source: true` (`controller`)
/// - `sv = 4`: `random_bottom: true` (`target_player`, `RecycleLibraryPlacement::RandomBottom`)
/// - `sv = 5`: `arrival_owner` (`$context.owner` -> `RecipientRef::ContextPlayer`)
/// - `sv = 7`: `return_owned_commanders: true` (`controller`)
///
/// Fails closed on `sv = 6` (`nonland_and_gain_life: true`) because `Operation::RecycleGraveyardsIntoLibraries`
/// does not emit the moved-count life gain alongside the library recycle.
pub fn lower_recycle_graveyards_into_libraries(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    const OP: &str = "recycle_graveyards_into_libraries";

    require_exact_keys(map, &["op", "player", "recycling"], OP)?;
    if ctx.schema_version < 6 {
        return Err(err(format!(
            "`{OP}` requires schema_version >= 6 (got {})",
            ctx.schema_version
        )));
    }

    let player = require_str(map, "player", OP)?;
    let recycling = map
        .get("recycling")
        .and_then(Value::as_object)
        .ok_or_else(|| err(format!("`{OP}` requires object field `recycling`")))?;
    let scope = recycling
        .get("scope")
        .and_then(Value::as_str)
        .ok_or_else(|| err(format!("`{OP}` recycling requires string field `scope`")))?;
    let sv = recycling
        .get("schema_version")
        .and_then(Value::as_u64)
        .ok_or_else(|| {
            err(format!(
                "`{OP}` recycling requires integer `schema_version`"
            ))
        })?;

    let mut include_hand = false;
    let mut include_source = false;
    let mut return_owned_commanders = false;
    let mut placement = RecycleLibraryPlacement::Shuffle;

    match sv {
        1 => {
            require_exact_keys(recycling, &["schema_version", "scope"], OP)?;
            if !matches!(
                (scope, player),
                ("controller", "$controller")
                    | ("target_player", "$target.0")
                    | ("all_players", "all")
            ) {
                return Err(err(format!(
                    "`{OP}` v1 unsupported `(scope={scope:?}, player={player:?})` pair"
                )));
            }
        }
        2 => {
            require_exact_keys(recycling, &["schema_version", "scope", "include_hand"], OP)?;
            if recycling.get("include_hand").and_then(Value::as_bool) != Some(true) {
                return Err(err(format!(
                    "`{OP}` v2 requires `recycling.include_hand: true`"
                )));
            }
            if !matches!(
                (scope, player),
                ("controller", "$controller") | ("all_players", "all")
            ) {
                return Err(err(format!(
                    "`{OP}` v2 `include_hand` unsupported `(scope={scope:?}, player={player:?})` pair"
                )));
            }
            include_hand = true;
        }
        3 => {
            require_exact_keys(
                recycling,
                &["schema_version", "scope", "include_source"],
                OP,
            )?;
            if recycling.get("include_source").and_then(Value::as_bool) != Some(true) {
                return Err(err(format!(
                    "`{OP}` v3 requires `recycling.include_source: true`"
                )));
            }
            if (scope, player) != ("controller", "$controller") {
                return Err(err(format!(
                    "`{OP}` v3 `include_source` requires `(scope=\"controller\", player=\"$controller\")`"
                )));
            }
            include_source = true;
        }
        4 => {
            require_exact_keys(
                recycling,
                &["schema_version", "scope", "random_bottom"],
                OP,
            )?;
            if recycling.get("random_bottom").and_then(Value::as_bool) != Some(true) {
                return Err(err(format!(
                    "`{OP}` v4 requires `recycling.random_bottom: true`"
                )));
            }
            if (scope, player) != ("target_player", "$target.0") {
                return Err(err(format!(
                    "`{OP}` v4 `random_bottom` requires `(scope=\"target_player\", player=\"$target.0\")`"
                )));
            }
            placement = RecycleLibraryPlacement::RandomBottom;
        }
        5 => {
            require_exact_keys(recycling, &["schema_version", "scope"], OP)?;
            if (scope, player) != ("arrival_owner", "$context.owner") {
                return Err(err(format!(
                    "`{OP}` v5 requires `(scope=\"arrival_owner\", player=\"$context.owner\")`"
                )));
            }
        }
        6 => {
            require_exact_keys(
                recycling,
                &["schema_version", "scope", "nonland_and_gain_life"],
                OP,
            )?;
            if recycling
                .get("nonland_and_gain_life")
                .and_then(Value::as_bool)
                != Some(true)
            {
                return Err(err(format!(
                    "`{OP}` v6 requires `recycling.nonland_and_gain_life: true`"
                )));
            }
            if (scope, player) != ("controller", "$controller") {
                return Err(err(format!(
                    "`{OP}` v6 `nonland_and_gain_life` requires `(scope=\"controller\", player=\"$controller\")`"
                )));
            }
            return Err(err(format!(
                "`{OP}` (scope `{scope}`, schema_version={sv}, `nonland_and_gain_life: true`) stays fail-closed until moved-count life gain is emitted alongside `Operation::RecycleGraveyardsIntoLibraries`"
            )));
        }
        7 => {
            require_exact_keys(
                recycling,
                &["schema_version", "scope", "return_owned_commanders"],
                OP,
            )?;
            if recycling
                .get("return_owned_commanders")
                .and_then(Value::as_bool)
                != Some(true)
            {
                return Err(err(format!(
                    "`{OP}` v7 requires `recycling.return_owned_commanders: true`"
                )));
            }
            if (scope, player) != ("controller", "$controller") {
                return Err(err(format!(
                    "`{OP}` v7 `return_owned_commanders` requires `(scope=\"controller\", player=\"$controller\")`"
                )));
            }
            return_owned_commanders = true;
        }
        _ => {
            return Err(err(format!(
                "`{OP}` unsupported recycling `schema_version={sv}` (expected 1..=7)"
            )));
        }
    }

    let players = match (scope, player) {
        ("controller", "$controller") => RecipientRef::Controller,
        ("all_players", "all") => RecipientRef::AllPlayers,
        ("arrival_owner", "$context.owner") => RecipientRef::ContextPlayer,
        ("target_player", "$target.0") => match targets {
            [TargetRequirement::Player | TargetRequirement::OpponentPlayer] => {
                RecipientRef::AnnouncedTarget { slot: 0 }
            }
            [TargetRequirement::TargetController] => RecipientRef::TargetController { slot: 0 },
            _ => {
                return Err(err(format!(
                    "`{OP}` scope `target_player` requires `$target.0` bound to a single player target"
                )));
            }
        },
        _ => {
            return Err(err(format!(
                "`{OP}` unsupported `(scope={scope:?}, player={player:?})` pair"
            )));
        }
    };

    Ok(Operation::RecycleGraveyardsIntoLibraries {
        players,
        include_hand,
        include_source,
        nonland_only: false,
        return_owned_commanders,
        placement,
    })
}

/// Closed fail-closed lowerer for `"return_random_graveyard_cards"` (11 corpus occ, 10 blocked).
///
/// Validates the exact `{op, actor, count, selection}` envelope (`actor == "$controller"`,
/// positive integer or `cast_x_effect_amount` `count`, `selection.{schema_version, subject, subtype}`)
/// and fails closed because no `Operation` variant models RNG-seeded random graveyard selection.
pub fn lower_return_random_graveyard_cards(
    _ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    _targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    const OP: &str = "return_random_graveyard_cards";

    require_exact_keys(map, &["op", "actor", "count", "selection"], OP)?;
    let actor = require_str(map, "actor", OP)?;
    if actor != "$controller" {
        return Err(err(format!(
            "`{OP}` unsupported actor binding `{actor}` (expected `\"$controller\"`)"
        )));
    }

    let count_desc = match map.get("count") {
        Some(Value::Number(n)) if n.as_u64().is_some_and(|v| v > 0) => {
            format!("{}", n.as_u64().unwrap())
        }
        Some(v) if is_cast_x_amount_descriptor(v) => "cast_x_effect_amount".to_string(),
        _ => {
            return Err(err(format!(
                "`{OP}` requires positive integer or `cast_x_effect_amount` field `count`"
            )));
        }
    };

    let selection = map
        .get("selection")
        .and_then(Value::as_object)
        .ok_or_else(|| err(format!("`{OP}` requires object field `selection`")))?;
    let _sv = selection
        .get("schema_version")
        .and_then(Value::as_u64)
        .ok_or_else(|| {
            err(format!(
                "`{OP}` selection requires integer `schema_version`"
            ))
        })?;
    let subject = selection
        .get("subject")
        .and_then(Value::as_str)
        .ok_or_else(|| err(format!("`{OP}` selection requires string field `subject`")))?;
    let subtype_desc = match selection.get("subtype") {
        Some(Value::Null) | None => "none".to_string(),
        Some(Value::String(s)) if !s.trim().is_empty() => s.clone(),
        _ => {
            return Err(err(format!(
                "`{OP}` selection field `subtype` must be null or a non-empty string"
            )));
        }
    };

    Err(err(format!(
        "`{OP}` (count={count_desc}, subject={subject:?}, subtype={subtype_desc}) requires missing RNG-seeded random graveyard-to-hand selection `Operation` variant (`Operation::ReturnToHand` requires a pre-declared target slot)"
    )))
}

/// Closed fail-closed lowerer for `"choose_target_player_graveyard_exile"` (6 corpus occ, 6 blocked).
///
/// Crucially, `Operation::MovePublicZoneSet { selection: PublicZoneSelection::Filtered { origin: Graveyard, destination: Exile, scope: TargetPlayer { slot: 0 }, .. } }`
/// exiles **every** card in the target player's graveyard, NOT a single card chosen by that player.
/// Failing closed preserves exact CR semantics until an interactive single-card choice variant exists.
pub fn lower_choose_target_player_graveyard_exile(
    _ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    const OP: &str = "choose_target_player_graveyard_exile";

    require_exact_keys(map, &["op", "player", "selection"], OP)?;
    let player = require_str(map, "player", OP)?;
    let selection = map
        .get("selection")
        .and_then(Value::as_object)
        .ok_or_else(|| err(format!("`{OP}` requires object field `selection`")))?;

    if selection.contains_key("graveyard_play_pair") || selection.contains_key("source") {
        return Err(err(
            "`choose_target_player_graveyard_exile` with `graveyard_play_pair` requires missing linked graveyard-play single-card exile choice variant",
        ));
    }

    if player != "$target.0" {
        return Err(err(format!(
            "`{OP}` unsupported player binding `{player}` (expected `\"$target.0\"`)"
        )));
    }
    if !matches!(targets, [t] if is_player_target(t)) {
        return Err(err(format!(
            "`{OP}` requires `$target.0` bound to a single player target"
        )));
    }

    let kind = selection
        .get("kind")
        .and_then(Value::as_str)
        .ok_or_else(|| err(format!("`{OP}` selection requires string field `kind`")))?;
    if kind != "one_owned_graveyard_card" {
        return Err(err(format!(
            "`{OP}` unsupported selection kind `{kind}` (expected `\"one_owned_graveyard_card\"`)"
        )));
    }
    if selection.contains_key("result") {
        return Err(err(
            "`choose_target_player_graveyard_exile` (`one_owned_graveyard_card` with `result`) requires missing target-player single-card graveyard-exile choice variant with conditional card-type followup (cannot use `MovePublicZoneSet`, which exiles all cards)",
        ));
    }

    Err(err(
        "`choose_target_player_graveyard_exile` (`one_owned_graveyard_card`) requires missing target-player single-card graveyard-exile choice variant (`Operation::MovePublicZoneSet` exiles all matching graveyard cards, not one player-chosen card)",
    ))
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::lowering::input::{AbilityIR, CardProgram, CardRecord, FaceIR};
    use _np_rules_native::game::artifacts::CardType;
    use _np_rules_native::game::artifacts::object_predicate::ObjectPredicate;
    use serde_json::json;

    fn make_ctx(event: &str, zone: &str, schema_version: u16) -> (CardRecord, CardProgram) {
        let ability = AbilityIR {
            key: format!("card-1:{event}:front:n1"),
            ability_id: format!("card-1:{event}:front:n1"),
            face_id: Some("front".to_string()),
            event: event.to_string(),
            active_zone: zone.to_string(),
            destination: (event == "resolve").then(|| "graveyard".to_string()),
            trust_level: "trusted".to_string(),
            capability_dependencies: vec![],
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
        let _ = schema_version;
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

    fn gy_object() -> TargetRequirement {
        TargetRequirement::Object {
            predicate: ObjectPredicate {
                zones: vec![Zone::Graveyard],
                ..ObjectPredicate::default()
            },
        }
    }

    #[test]
    fn return_graveyard_card_to_owner_hand_exact_shapes() {
        let (rec, prog) = make_ctx("resolve", "stack", 6);
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        let mut derivs = Vec::new();

        // Plain $target.0 -> ReturnToHand
        let plain = json!({ "op": "return_graveyard_card_to_owner_hand", "card": "$target.0" });
        assert_eq!(
            lower_return_graveyard_card_to_owner_hand(
                &ctx,
                as_map(&plain),
                &[own_gy_creature()],
                &mut derivs
            )
            .unwrap(),
            Operation::ReturnToHand { target: 0 }
        );

        // schema_version: 3 with OwnGraveyard -> ReturnToHand
        let v3_own = json!({
            "op": "return_graveyard_card_to_owner_hand",
            "card": "$target.0",
            "schema_version": 3,
        });
        assert_eq!(
            lower_return_graveyard_card_to_owner_hand(
                &ctx,
                as_map(&v3_own),
                &[own_gy_creature()],
                &mut derivs
            )
            .unwrap(),
            Operation::ReturnToHand { target: 0 }
        );

        // Disturbing Plot / Endbringer's Revel / Mine Excavation: schema_version 3 with
        // AnyGraveyard or Object { zones: [Graveyard] } lowers at schema-v6+ (matches admission.rs).
        assert_eq!(
            lower_return_graveyard_card_to_owner_hand(
                &ctx,
                as_map(&v3_own),
                &[any_gy_creature()],
                &mut derivs
            )
            .unwrap(),
            Operation::ReturnToHand { target: 0 }
        );
        assert_eq!(
            lower_return_graveyard_card_to_owner_hand(
                &ctx,
                as_map(&v3_own),
                &[gy_object()],
                &mut derivs
            )
            .unwrap(),
            Operation::ReturnToHand { target: 0 }
        );

        // Pre-V6 AnyGraveyard / Object { zones: [Graveyard] } still fails closed.
        let (rec5, prog5) = make_ctx("resolve", "stack", 5);
        let base5 = LoweringContext::new(&rec5, &prog5, 5);
        let ctx5 = base5
            .for_ability(&prog5.abilities[0])
            .unwrap()
            .for_instruction(0);
        let err_any_v5 = lower_return_graveyard_card_to_owner_hand(
            &ctx5,
            as_map(&v3_own),
            &[any_gy_creature()],
            &mut derivs,
        )
        .unwrap_err();
        assert!(err_any_v5.message.contains("schema-v6+"));
        let err_obj_v5 = lower_return_graveyard_card_to_owner_hand(
            &ctx5,
            as_map(&v3_own),
            &[gy_object()],
            &mut derivs,
        )
        .unwrap_err();
        assert!(err_obj_v5.message.contains("schema-v6+"));

        // Demonic Vigor: $context.card + expected_zone_change_counter (v2 LKI) lowers at v6+
        let lki = json!({
            "op": "return_graveyard_card_to_owner_hand",
            "card": "$context.card",
            "expected_zone_change_counter": "$context.card_zone_change_counter",
            "schema_version": 2,
        });
        assert_eq!(
            lower_return_graveyard_card_to_owner_hand(&ctx, as_map(&lki), &[], &mut derivs)
                .unwrap(),
            Operation::ReturnContextCardLkiToOwnerHand {
                require_graveyard: true,
                expected_zone_change_counter: true,
            }
        );
        // Pre-V6 and non-empty targets fail closed for v2 LKI
        assert!(
            lower_return_graveyard_card_to_owner_hand(&ctx5, as_map(&lki), &[], &mut derivs)
                .unwrap_err()
                .message
                .contains("schema-v6+")
        );
        assert!(
            lower_return_graveyard_card_to_owner_hand(
                &ctx,
                as_map(&lki),
                &[own_gy_creature()],
                &mut derivs
            )
            .is_err()
        );
        // Mismatched ZCC binding (dot instead of underscore) is rejected strictly
        let lki_dot = json!({
            "op": "return_graveyard_card_to_owner_hand",
            "card": "$context.card",
            "expected_zone_change_counter": "$context.card.zone_change_counter",
            "schema_version": 2,
        });
        assert!(
            lower_return_graveyard_card_to_owner_hand(
                &ctx,
                as_map(&lki_dot),
                &[],
                &mut derivs
            )
            .is_err()
        );

        // Cemetery Recruitment: graveyard_return_subtype_draw
        let sub_draw = json!({
            "op": "return_graveyard_card_to_owner_hand",
            "card": "$target.0",
            "graveyard_return_subtype_draw": { "schema_version": 115, "subtype": "zombie" },
        });
        assert!(
            lower_return_graveyard_card_to_owner_hand(
                &ctx,
                as_map(&sub_draw),
                &[own_gy_creature()],
                &mut derivs
            )
            .unwrap_err()
            .message
            .contains("graveyard_return_subtype_draw")
        );

        // Mirkwood Elk: subtype_gy_return_power_life
        let power_life = json!({
            "op": "return_graveyard_card_to_owner_hand",
            "card": "$target.0",
            "subtype_gy_return_power_life": { "schema_version": 1, "subtype": "elf" },
        });
        assert!(
            lower_return_graveyard_card_to_owner_hand(
                &ctx,
                as_map(&power_life),
                &[own_gy_creature()],
                &mut derivs
            )
            .unwrap_err()
            .message
            .contains("subtype_gy_return_power_life")
        );
    }

    #[test]
    fn return_graveyard_targets_to_owner_hand_exact_shapes() {
        let (rec, prog) = make_ctx("resolve", "stack", 6);
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        let mut derivs = Vec::new();

        // Single OwnGraveyard slot -> ReturnToHand
        let one = json!({
            "op": "return_graveyard_targets_to_owner_hand",
            "cards": "$targets",
            "maximum_targets": 1,
        });
        assert_eq!(
            lower_return_graveyard_targets_to_owner_hand(
                &ctx,
                as_map(&one),
                &[own_gy_creature()],
                &mut derivs
            )
            .unwrap(),
            Operation::ReturnToHand { target: 0 }
        );

        // Two OwnGraveyard slots at V6 -> ReturnToHandTargets { targets: [0, 1] }
        let two = json!({
            "op": "return_graveyard_targets_to_owner_hand",
            "cards": "$targets",
            "maximum_targets": 2,
        });
        assert_eq!(
            lower_return_graveyard_targets_to_owner_hand(
                &ctx,
                as_map(&two),
                &[own_gy_creature(), own_gy_creature()],
                &mut derivs
            )
            .unwrap(),
            Operation::ReturnToHandTargets {
                targets: vec![0, 1],
            }
        );

        // Four OwnGraveyard slots at V6 -> ReturnToHandTargets { targets: [0, 1, 2, 3] }
        let four = json!({
            "op": "return_graveyard_targets_to_owner_hand",
            "cards": "$targets",
            "maximum_targets": 4,
        });
        assert_eq!(
            lower_return_graveyard_targets_to_owner_hand(
                &ctx,
                as_map(&four),
                &[
                    own_gy_creature(),
                    own_gy_creature(),
                    own_gy_creature(),
                    own_gy_creature(),
                ],
                &mut derivs
            )
            .unwrap(),
            Operation::ReturnToHandTargets {
                targets: vec![0, 1, 2, 3],
            }
        );

        // Five OwnGraveyard slots at V6 fail closed (count > 4)
        let five = json!({
            "op": "return_graveyard_targets_to_owner_hand",
            "cards": "$targets",
            "maximum_targets": 5,
        });
        assert!(
            lower_return_graveyard_targets_to_owner_hand(
                &ctx,
                as_map(&five),
                &[
                    own_gy_creature(),
                    own_gy_creature(),
                    own_gy_creature(),
                    own_gy_creature(),
                    own_gy_creature(),
                ],
                &mut derivs
            )
            .unwrap_err()
            .message
            .contains("ReturnToHandTargets")
        );

        // Two OwnGraveyard slots at V5 fail closed (pre-V6 multi-slot)
        let (rec_v5, prog_v5) = make_ctx("resolve", "stack", 5);
        let base_v5 = LoweringContext::new(&rec_v5, &prog_v5, 5);
        let ctx_v5 = base_v5
            .for_ability(&prog_v5.abilities[0])
            .unwrap()
            .for_instruction(0);
        assert!(
            lower_return_graveyard_targets_to_owner_hand(
                &ctx_v5,
                as_map(&two),
                &[own_gy_creature(), own_gy_creature()],
                &mut derivs
            )
            .unwrap_err()
            .message
            .contains("schema-v6+")
        );

        // Wildest Dreams: cast_x_effect_amount
        let x_ret = json!({
            "op": "return_graveyard_targets_to_owner_hand",
            "announced_target_count": true,
            "cards": "$targets",
            "maximum_targets": {
                "coefficient": 1,
                "kind": "cast_x_effect_amount",
                "schema_version": 1,
            },
        });
        assert!(
            lower_return_graveyard_targets_to_owner_hand(&ctx, as_map(&x_ret), &[], &mut derivs)
                .unwrap_err()
                .message
                .contains("cast_x_effect_amount")
        );

        // Exceeds maximum_targets
        assert!(
            lower_return_graveyard_targets_to_owner_hand(
                &ctx,
                as_map(&one),
                &[own_gy_creature(), own_gy_creature()],
                &mut derivs
            )
            .unwrap_err()
            .message
            .contains("exceeds")
        );
    }

    #[test]
    fn exile_public_graveyard_card_widened_admission_sources_and_gaps() {
        let mut derivs = Vec::new();
        let plain = json!({ "op": "exile_public_graveyard_card", "card": "$target.0" });

        // All V6+ battlefield events matching effects/admission.rs::graveyard_exile_allowed
        for (ev, zone) in [
            ("resolve", "stack"),
            ("activate", "battlefield"),
            ("permanent.enter.self", "battlefield"),
            ("creature.attacks", "battlefield"),
            ("permanent.tap", "battlefield"),
            ("creature.dies.self", "battlefield"),
            ("permanent.graveyard.self", "battlefield"),
            ("permanent.leave.self", "battlefield"),
        ] {
            let (rec, prog) = make_ctx(ev, zone, 6);
            let base = LoweringContext::new(&rec, &prog, 6);
            let ctx = base
                .for_ability(&prog.abilities[0])
                .unwrap()
                .for_instruction(0);
            assert_eq!(
                lower_exile_public_graveyard_card(
                    &ctx,
                    as_map(&plain),
                    &[gy_object()],
                    &mut derivs
                )
                .unwrap(),
                Operation::Exile { target: 0 },
                "expected ({ev}, {zone}) to lower"
            );
        }

        // Disposal Mummy / Leonin of the Lost Pride / Disruptor Wanderglyph:
        // V6+ AnyGraveyard/OwnGraveyard exile targets lower to Operation::Exile { target: 0 }.
        for (ev, zone) in [
            ("permanent.enter.self", "battlefield"),
            ("creature.dies.self", "battlefield"),
            ("creature.attacks", "battlefield"),
        ] {
            let (rec, prog) = make_ctx(ev, zone, 6);
            let base = LoweringContext::new(&rec, &prog, 6);
            let ctx = base
                .for_ability(&prog.abilities[0])
                .unwrap()
                .for_instruction(0);
            assert_eq!(
                lower_exile_public_graveyard_card(
                    &ctx,
                    as_map(&plain),
                    &[any_gy_creature()],
                    &mut derivs
                )
                .unwrap(),
                Operation::Exile { target: 0 },
                "expected ({ev}, {zone}) with AnyGraveyard to lower at v6"
            );
        }

        // Pre-V6 activated ability and pre-V6 AnyGraveyard fail closed
        let (rec, prog) = make_ctx("activate", "battlefield", 5);
        let base = LoweringContext::new(&rec, &prog, 5);
        let ctx_v5 = base
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        assert!(
            lower_exile_public_graveyard_card(&ctx_v5, as_map(&plain), &[gy_object()], &mut derivs)
                .is_err()
        );
        assert!(
            lower_exile_public_graveyard_card(
                &ctx_v5,
                as_map(&plain),
                &[any_gy_creature()],
                &mut derivs
            )
            .unwrap_err()
            .message
            .contains("schema-v6+")
        );

        // Linked-exile variants fail closed with exact gap messages
        let (rec, prog) = make_ctx("activate", "battlefield", 6);
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);

        let lazav = json!({
            "op": "exile_public_graveyard_card",
            "card": "$target.0",
            "ability_pair": "$context.linked_clue_copy_pair",
            "linked_clue_copy_version": 1,
        });
        assert!(
            lower_exile_public_graveyard_card(&ctx, as_map(&lazav), &[gy_object()], &mut derivs)
                .unwrap_err()
                .message
                .contains("linked_clue_copy_version")
        );

        let patchwork = json!({
            "op": "exile_public_graveyard_card",
            "card": "$target.0",
            "linked_self_activation_binding": "ability-exile:501af5d3f4e4cfaa42227bc9",
        });
        assert!(
            lower_exile_public_graveyard_card(
                &ctx,
                as_map(&patchwork),
                &[gy_object()],
                &mut derivs
            )
            .unwrap_err()
            .message
            .contains("linked_self_activation_binding")
        );

        let chemister = json!({
            "op": "exile_public_graveyard_card",
            "card": "$target.0",
            "spell_pair": "graveyard-instant-sorcery:linked-free-casts-v1",
        });
        assert!(
            lower_exile_public_graveyard_card(
                &ctx,
                as_map(&chemister),
                &[gy_object()],
                &mut derivs
            )
            .unwrap_err()
            .message
            .contains("spell_pair")
        );
    }

    #[test]
    fn exile_public_graveyard_targets_exact_shapes() {
        let (rec, prog) = make_ctx("creature.attacks", "battlefield", 6);
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        let mut derivs = Vec::new();

        // Single Object graveyard target -> Exile { target: 0 }
        let one = json!({
            "op": "exile_public_graveyard_targets",
            "cards": "$targets",
            "maximum_targets": 1,
        });
        assert_eq!(
            lower_exile_public_graveyard_targets(&ctx, as_map(&one), &[gy_object()], &mut derivs)
                .unwrap(),
            Operation::Exile { target: 0 }
        );

        // Multiple graveyard slots -> ExileTargets { targets: [0, 1] }
        let three = json!({
            "op": "exile_public_graveyard_targets",
            "cards": "$targets",
            "maximum_targets": 3,
        });
        assert_eq!(
            lower_exile_public_graveyard_targets(
                &ctx,
                as_map(&three),
                &[gy_object(), gy_object()],
                &mut derivs
            )
            .unwrap(),
            Operation::ExileTargets {
                targets: vec![0, 1],
            }
        );

        // Uchuulon: followup fails closed
        let followup = json!({
            "op": "exile_public_graveyard_targets",
            "cards": "$targets",
            "maximum_targets": 1,
            "followup": {
                "outcome": "create_source_copy",
                "schema_version": 1,
                "scope": "up_to_one_opponent_creature",
            },
        });
        assert!(
            lower_exile_public_graveyard_targets(
                &ctx,
                as_map(&followup),
                &[gy_object()],
                &mut derivs
            )
            .unwrap_err()
            .message
            .contains("create_source_copy")
        );

        // Pit of Offerings: linked_graveyard_mana_pair fails closed
        let pit = json!({
            "op": "exile_public_graveyard_targets",
            "cards": "$targets",
            "maximum_targets": 3,
            "linked_graveyard_mana_pair": "ability-exile:96e4e0cf9dbccdf955f128ad",
            "linked_graveyard_mana_source": "$context.linked_graveyard_mana_source",
        });
        assert!(
            lower_exile_public_graveyard_targets(&ctx, as_map(&pit), &[gy_object()], &mut derivs)
                .unwrap_err()
                .message
                .contains("linked_graveyard_mana_pair")
        );

        // Rats' Feast: announced_target_count / cast_x_effect_amount
        let rats = json!({
            "op": "exile_public_graveyard_targets",
            "announced_target_count": true,
            "cards": "$targets",
            "maximum_targets": {
                "coefficient": 1,
                "kind": "cast_x_effect_amount",
                "schema_version": 1,
            },
        });
        assert!(
            lower_exile_public_graveyard_targets(&ctx, as_map(&rats), &[], &mut derivs)
                .unwrap_err()
                .message
                .contains("maximum_targets")
        );

        // V6+ OwnGraveyard / AnyGraveyard lower for ExileTargets (matches admission.rs)
        assert_eq!(
            lower_exile_public_graveyard_targets(
                &ctx,
                as_map(&three),
                &[any_gy_creature(), own_gy_creature()],
                &mut derivs
            )
            .unwrap(),
            Operation::ExileTargets {
                targets: vec![0, 1],
            }
        );

        // Pre-V6 OwnGraveyard / AnyGraveyard fail closed for ExileTargets
        let (v5rec, v5prog) = make_ctx("resolve", "stack", 5);
        let v5base = LoweringContext::new(&v5rec, &v5prog, 5);
        let v5ctx = v5base
            .for_ability(&v5prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        let err_any = lower_exile_public_graveyard_targets(
            &v5ctx,
            as_map(&three),
            &[any_gy_creature(), any_gy_creature()],
            &mut derivs,
        )
        .unwrap_err();
        assert!(err_any.message.contains("schema-v6+"));

        // Unadmitted battlefield event (step.begin) fails closed even for multi-slot Object GY
        let (srec, sprog) = make_ctx("step.begin", "battlefield", 6);
        let sbase = LoweringContext::new(&srec, &sprog, 6);
        let sctx = sbase
            .for_ability(&sprog.abilities[0])
            .unwrap()
            .for_instruction(0);
        assert!(
            lower_exile_public_graveyard_targets(
                &sctx,
                as_map(&three),
                &[gy_object(), gy_object()],
                &mut derivs
            )
            .unwrap_err()
            .message
            .contains("step.begin")
        );

        // Spell source (v4+) single Object GY target -> Exile { target: 0 }, while multi-slot
        // ExileTargets requires schema-v6+ (matches Operation::requires_v6 and admission.rs).
        let (sprec, spprog) = make_ctx("resolve", "stack", 4);
        let spbase = LoweringContext::new(&sprec, &spprog, 4);
        let spctx = spbase
            .for_ability(&spprog.abilities[0])
            .unwrap()
            .for_instruction(0);
        assert_eq!(
            lower_exile_public_graveyard_targets(&spctx, as_map(&one), &[gy_object()], &mut derivs)
                .unwrap(),
            Operation::Exile { target: 0 }
        );
        assert!(
            lower_exile_public_graveyard_targets(
                &spctx,
                as_map(&three),
                &[gy_object(), gy_object()],
                &mut derivs
            )
            .unwrap_err()
            .message
            .contains("schema-v6+")
        );

        // Spell source (v6+) with 2 Object GY targets -> ExileTargets { targets: [0, 1] },
        // while 5 slots fails closed (admission.rs 4-slot cap).
        let (sp6rec, sp6prog) = make_ctx("resolve", "stack", 6);
        let sp6base = LoweringContext::new(&sp6rec, &sp6prog, 6);
        let sp6ctx = sp6base
            .for_ability(&sp6prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        assert_eq!(
            lower_exile_public_graveyard_targets(
                &sp6ctx,
                as_map(&three),
                &[gy_object(), gy_object()],
                &mut derivs
            )
            .unwrap(),
            Operation::ExileTargets {
                targets: vec![0, 1],
            }
        );
        let five = json!({
            "op": "exile_public_graveyard_targets",
            "cards": "$targets",
            "maximum_targets": 5,
        });
        assert!(
            lower_exile_public_graveyard_targets(
                &sp6ctx,
                as_map(&five),
                &[
                    gy_object(),
                    gy_object(),
                    gy_object(),
                    gy_object(),
                    gy_object()
                ],
                &mut derivs
            )
            .unwrap_err()
            .message
            .contains("4-slot")
        );

        // owner_seat, linked_activation_binding, and $target_group.* fail closed
        let frog = json!({
            "op": "exile_public_graveyard_targets",
            "cards": "$targets",
            "maximum_targets": 2,
            "owner_seat": "$context.target",
        });
        assert!(
            lower_exile_public_graveyard_targets(&ctx, as_map(&frog), &[], &mut derivs)
                .unwrap_err()
                .message
                .contains("owner_seat")
        );

        let hazel = json!({
            "op": "exile_public_graveyard_targets",
            "cards": "$targets",
            "maximum_targets": 1,
            "linked_activation_binding": "ability-exile:test",
        });
        assert!(
            lower_exile_public_graveyard_targets(&ctx, as_map(&hazel), &[], &mut derivs)
                .unwrap_err()
                .message
                .contains("linked_activation_binding")
        );

        let rise = json!({
            "op": "exile_public_graveyard_targets",
            "cards": "$target_group.clause_1",
            "maximum_targets": 1,
        });
        assert!(
            lower_exile_public_graveyard_targets(&ctx, as_map(&rise), &[], &mut derivs)
                .unwrap_err()
                .message
                .contains("$target_group.")
        );
    }

    #[test]
    fn fail_closed_exact_gap_handlers() {
        let (rec, prog) = make_ctx("resolve", "stack", 6);
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        let mut derivs = Vec::new();

        // choose_own_graveyard_return
        let inc = json!({
            "op": "choose_own_graveyard_return",
            "player": "$controller",
            "selection": { "schema_version": 11, "types_any": ["creature"] },
        });
        assert!(
            lower_choose_own_graveyard_return(&ctx, as_map(&inc), &[], &mut derivs)
                .unwrap_err()
                .message
                .contains("creature")
        );

        let skull = json!({
            "op": "choose_own_graveyard_return",
            "player": "$controller",
            "opponent_hand_return": "opponent",
        });
        assert!(
            lower_choose_own_graveyard_return(&ctx, as_map(&skull), &[], &mut derivs)
                .unwrap_err()
                .message
                .contains("opponent_hand_return")
        );

        let tech = json!({
            "op": "choose_own_graveyard_return",
            "player": "$controller",
            "selection": { "schema_version": 13, "total_mana_value_max": 6, "types_any": [] },
        });
        assert!(
            lower_choose_own_graveyard_return(&ctx, as_map(&tech), &[], &mut derivs)
                .unwrap_err()
                .message
                .contains("total_mana_value_max")
        );

        // recycle_graveyards_into_libraries
        let clear = json!({
            "op": "recycle_graveyards_into_libraries",
            "player": "$target.0",
            "recycling": { "schema_version": 1, "scope": "target_player" },
        });
        assert_eq!(
            lower_recycle_graveyards_into_libraries(
                &ctx,
                as_map(&clear),
                &[TargetRequirement::Player],
                &mut derivs
            )
            .unwrap(),
            Operation::RecycleGraveyardsIntoLibraries {
                players: RecipientRef::AnnouncedTarget { slot: 0 },
                include_hand: false,
                include_source: false,
                nonland_only: false,
                return_owned_commanders: false,
                placement: RecycleLibraryPlacement::Shuffle,
            }
        );

        let game_plan = json!({
            "op": "recycle_graveyards_into_libraries",
            "player": "all",
            "recycling": { "include_hand": true, "schema_version": 2, "scope": "all_players" },
        });
        assert_eq!(
            lower_recycle_graveyards_into_libraries(&ctx, as_map(&game_plan), &[], &mut derivs)
                .unwrap(),
            Operation::RecycleGraveyardsIntoLibraries {
                players: RecipientRef::AllPlayers,
                include_hand: true,
                include_source: false,
                nonland_only: false,
                return_owned_commanders: false,
                placement: RecycleLibraryPlacement::Shuffle,
            }
        );

        let elixir = json!({
            "op": "recycle_graveyards_into_libraries",
            "player": "$controller",
            "recycling": { "include_source": true, "schema_version": 3, "scope": "controller" },
        });
        assert_eq!(
            lower_recycle_graveyards_into_libraries(&ctx, as_map(&elixir), &[], &mut derivs)
                .unwrap(),
            Operation::RecycleGraveyardsIntoLibraries {
                players: RecipientRef::Controller,
                include_hand: false,
                include_source: true,
                nonland_only: false,
                return_owned_commanders: false,
                placement: RecycleLibraryPlacement::Shuffle,
            }
        );

        let endurance = json!({
            "op": "recycle_graveyards_into_libraries",
            "player": "$target.0",
            "recycling": { "random_bottom": true, "schema_version": 4, "scope": "target_player" },
        });
        assert_eq!(
            lower_recycle_graveyards_into_libraries(
                &ctx,
                as_map(&endurance),
                &[TargetRequirement::Player],
                &mut derivs
            )
            .unwrap(),
            Operation::RecycleGraveyardsIntoLibraries {
                players: RecipientRef::AnnouncedTarget { slot: 0 },
                include_hand: false,
                include_source: false,
                nonland_only: false,
                return_owned_commanders: false,
                placement: RecycleLibraryPlacement::RandomBottom,
            }
        );

        let kozilek = json!({
            "op": "recycle_graveyards_into_libraries",
            "player": "$context.owner",
            "recycling": { "schema_version": 5, "scope": "arrival_owner" },
        });
        assert_eq!(
            lower_recycle_graveyards_into_libraries(&ctx, as_map(&kozilek), &[], &mut derivs)
                .unwrap(),
            Operation::RecycleGraveyardsIntoLibraries {
                players: RecipientRef::ContextPlayer,
                include_hand: false,
                include_source: false,
                nonland_only: false,
                return_owned_commanders: false,
                placement: RecycleLibraryPlacement::Shuffle,
            }
        );

        let nonland_life = json!({
            "op": "recycle_graveyards_into_libraries",
            "player": "$controller",
            "recycling": { "nonland_and_gain_life": true, "schema_version": 6, "scope": "controller" },
        });
        assert!(
            lower_recycle_graveyards_into_libraries(&ctx, as_map(&nonland_life), &[], &mut derivs)
                .unwrap_err()
                .message
                .contains("nonland_and_gain_life")
        );

        let campfire = json!({
            "op": "recycle_graveyards_into_libraries",
            "player": "$controller",
            "recycling": { "return_owned_commanders": true, "schema_version": 7, "scope": "controller" },
        });
        assert_eq!(
            lower_recycle_graveyards_into_libraries(&ctx, as_map(&campfire), &[], &mut derivs)
                .unwrap(),
            Operation::RecycleGraveyardsIntoLibraries {
                players: RecipientRef::Controller,
                include_hand: false,
                include_source: false,
                nonland_only: false,
                return_owned_commanders: true,
                placement: RecycleLibraryPlacement::Shuffle,
            }
        );

        let (rec_v5, prog_v5) = make_ctx("resolve", "stack", 5);
        let base_v5 = LoweringContext::new(&rec_v5, &prog_v5, 5);
        let ctx_v5 = base_v5
            .for_ability(&prog_v5.abilities[0])
            .unwrap()
            .for_instruction(0);
        assert!(
            lower_recycle_graveyards_into_libraries(&ctx_v5, as_map(&kozilek), &[], &mut derivs)
                .unwrap_err()
                .message
                .contains("schema_version >= 6")
        );

        // return_random_graveyard_cards
        let devils = json!({
            "op": "return_random_graveyard_cards",
            "actor": "$controller",
            "count": 1,
            "selection": {
                "schema_version": 1,
                "subject": "instant or sorcery card",
                "subtype": null,
            },
        });
        assert!(
            lower_return_random_graveyard_cards(&ctx, as_map(&devils), &[], &mut derivs)
                .unwrap_err()
                .message
                .contains("RNG-seeded")
        );

        let reap = json!({
            "op": "return_random_graveyard_cards",
            "actor": "$controller",
            "count": { "coefficient": 1, "kind": "cast_x_effect_amount", "schema_version": 1 },
            "selection": { "schema_version": 1, "subject": "card", "subtype": null },
        });
        assert!(
            lower_return_random_graveyard_cards(&ctx, as_map(&reap), &[], &mut derivs)
                .unwrap_err()
                .message
                .contains("cast_x_effect_amount")
        );

        // choose_target_player_graveyard_exile
        let claws = json!({
            "op": "choose_target_player_graveyard_exile",
            "player": "$target.0",
            "selection": { "kind": "one_owned_graveyard_card", "schema_version": 1 },
        });
        assert!(
            lower_choose_target_player_graveyard_exile(
                &ctx,
                as_map(&claws),
                &[TargetRequirement::Player],
                &mut derivs
            )
            .unwrap_err()
            .message
            .contains("MovePublicZoneSet")
        );

        let shovel = json!({
            "op": "choose_target_player_graveyard_exile",
            "player": "$target.0",
            "selection": {
                "kind": "one_owned_graveyard_card",
                "result": { "card_type": "creature", "life_gain": 2, "schema_version": 1 },
                "schema_version": 2,
            },
        });
        assert!(
            lower_choose_target_player_graveyard_exile(
                &ctx,
                as_map(&shovel),
                &[TargetRequirement::Player],
                &mut derivs
            )
            .unwrap_err()
            .message
            .contains("result")
        );

        let gatekeeper = json!({
            "op": "choose_target_player_graveyard_exile",
            "player": "$controller",
            "selection": {
                "graveyard_play_pair": "ability-exile:732454c0132ac916b54c7fd6",
                "source": "$context.linked_play_source",
            },
        });
        assert!(
            lower_choose_target_player_graveyard_exile(&ctx, as_map(&gatekeeper), &[], &mut derivs)
                .unwrap_err()
                .message
                .contains("graveyard_play_pair")
        );
    }

    #[test]
    fn parse_return_context_card_lki_v2_validates_strict_schema() {
        let valid = json!({
            "op": "return_graveyard_card_to_owner_hand",
            "schema_version": 2,
            "card": "$context.card",
            "expected_zone_change_counter": "$context.card_zone_change_counter",
        });
        assert_eq!(parse_return_context_card_lki_v2(as_map(&valid)).unwrap(), (true, true));

        let wrong_sv = json!({
            "op": "return_graveyard_card_to_owner_hand",
            "schema_version": 3,
            "card": "$context.card",
            "expected_zone_change_counter": "$context.card_zone_change_counter",
        });
        assert!(parse_return_context_card_lki_v2(as_map(&wrong_sv)).is_err());

        let wrong_card = json!({
            "op": "return_graveyard_card_to_owner_hand",
            "schema_version": 2,
            "card": "$target.0",
            "expected_zone_change_counter": "$context.card_zone_change_counter",
        });
        assert!(parse_return_context_card_lki_v2(as_map(&wrong_card)).is_err());

        let wrong_zcc = json!({
            "op": "return_graveyard_card_to_owner_hand",
            "schema_version": 2,
            "card": "$context.card",
            "expected_zone_change_counter": "$context.other.zone_change_counter",
        });
        assert!(parse_return_context_card_lki_v2(as_map(&wrong_zcc)).is_err());

        let extra_key = json!({
            "op": "return_graveyard_card_to_owner_hand",
            "schema_version": 2,
            "card": "$context.card",
            "expected_zone_change_counter": "$context.card_zone_change_counter",
            "extra": true,
        });
        assert!(parse_return_context_card_lki_v2(as_map(&extra_key)).is_err());
    }
}
