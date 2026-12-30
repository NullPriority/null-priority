//! Wave 9 standalone lowering helpers for combat and keyword-action opcodes.
//!
//! Covers every opcode audited from `np_project_v6_wave6/results.jsonl` and
//! `corpus_enriched_jsonl`:
//! - **Lowered on existing `Operation::*` variants**:
//!   - `become_monarch` (Wave 6: `0` blocked; wired via `w9_misc_tail::lower_become_monarch`) ->
//!     [`Operation::AcquireMonarch`] for `player == "$controller"` (schema v6+)
//!   - `explore` (Wave 6: `1` direct shape block remaining: `Deadeye Tracker`) ->
//!     [`Operation::Library`] with [`LibraryInstruction::Explore`] for both
//!     `$source` and `$source.zone_object` (self, even when earlier clauses
//!     declare ability targets) and `$target.0` (targeted creature)
//!   - `untap_targets` (Wave 6: `20/21` closed `{"cards": "$targets", "maximum_targets": N}`) ->
//!     [`Operation::UntapTarget`] (single) or [`Operation::Sequence`] of
//!     [`Operation::UntapTarget`] (multi); ready for `instructions.rs` registration
//!   - `goad` -> [`Operation::Goad`] for v6+, single creature target `$target.0`,
//!     optional boolean `rest_of_game` and optional `schema_version: 2` (riders
//!     `following_declaration_rule`, `watched_combat_draw_version`,
//!     `attack_history_targets`, and `predicate` fail closed)
//!   - `detain` / `detain_permanents` -> [`Operation::Detain`] (single) or
//!     [`Operation::Sequence`] of [`Operation::Detain`] (multi) for v6+, either
//!     single permanent target `$target.0` or corpus shape
//!     `{"cards": "$targets", "schema_version": 1}` (`maximum_mana_value` fails
//!     closed)
//!   - `suspect` / `suspect_permanent` -> [`Operation::Suspect`] (single) or
//!     [`Operation::Sequence`] of [`Operation::Suspect`] (multi) for v6+, either
//!     single creature target `$target.0` or corpus shape `{"cards": "$targets"}`
//!     (`clear` and `$target_group.*` fail closed)
//!   - `manifest` / `manifest_card` -> [`Operation::ManifestTop`] for v6+,
//!     `mode == "top"`, `player == "$controller"`, untargeted (`dread`,
//!     `death_counter_count`, attachment/aura/counter riders fail closed)
//! - **Explicitly fail-closed with exact gap diagnostics** (no closed `Operation::*`
//!   variant exists yet):
//!   - `fight`, `bite` (canonical corpus uses `creature_power_damage`)
//!   - `connive` (Wave 6: `29` direct opcode blocks)
//!   - `manifest_dread` (encoded as `manifest_card` with `mode: "dread"`)
//!   - `cloak` (cast permission lives in `face_down.rs`; no instruction op)
//!   - `extra_combat`, `untap_and_extra_combat` (encoded via `extra_combat_after_untap`)
//!   - `remove_from_combat` (Wave 6: `2` direct opcode blocks)
//!
//! Every public helper matches `instructions::Handler`:
//! `fn(&LoweringContext<'_>, &Map<String, Value>, &[TargetRequirement], &mut Vec<TokenDefinition>) -> LoweringResult<Operation>`.

use std::collections::BTreeSet;

use serde_json::{Map, Value};

use crate::game::artifacts::action_targets::TargetRequirement;
use crate::game::artifacts::instruction::{Operation, RecipientRef};
use crate::game::artifacts::library::LibraryInstruction;
use crate::game::artifacts::TokenDefinition;

use super::context::{LoweringContext, LoweringError, LoweringResult};
use super::targets::{is_creature_target_list, is_permanent_target_list};

const EXPLORE_EVENTS: &[(&str, &str)] = &[
    ("resolve", "stack"),
    ("activate", "battlefield"),
    ("permanent.enter.self", "battlefield"),
    ("creature.attacks", "battlefield"),
    ("creature.dies.self", "battlefield"),
];

fn err(msg: impl Into<String>) -> LoweringError {
    LoweringError::native(msg)
}

fn str_field<'a>(map: &'a Map<String, Value>, key: &str) -> Option<&'a str> {
    map.get(key).and_then(Value::as_str)
}

fn exact_keys(map: &Map<String, Value>, expected: &[&str]) -> bool {
    map.len() == expected.len() && expected.iter().all(|k| map.contains_key(*k))
}

fn require_exact_keys(
    op: &str,
    map: &Map<String, Value>,
    expected: &[&str],
) -> LoweringResult<()> {
    if exact_keys(map, expected) {
        Ok(())
    } else {
        Err(err(format!(
            "{op} has unexpected fields: got {:?}, expected {:?}",
            map.keys().collect::<BTreeSet<_>>(),
            expected
        )))
    }
}

fn require_event_zone_in(ctx: &LoweringContext<'_>, allowed: &[(&str, &str)]) -> LoweringResult<()> {
    let ability = ctx
        .current_ability
        .ok_or_else(|| err("instruction requires a current ability context"))?;
    let pair = (ability.event.as_str(), ability.active_zone.as_str());
    if allowed.contains(&pair) {
        Ok(())
    } else {
        Err(err(format!(
            "instruction event/zone ({}, {}) is not admitted",
            pair.0, pair.1
        )))
    }
}

// ============================================================================
// Closed lowerers backed by existing `Operation::*` variants
// ============================================================================

/// Lower `become_monarch` (`{"op": "become_monarch", "player": "$controller"}`)
/// into [`Operation::AcquireMonarch`].
///
/// Corpus audit (wave 5): 50/50 blocked findings share exact shape
/// `{"op": "become_monarch", "player": "$controller"}` (43 directly blocked on
/// missing opcode).
pub(super) fn lower_become_monarch(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 6 {
        return Err(err("become_monarch requires schema version 6+"));
    }
    require_exact_keys("become_monarch", map, &["op", "player"])?;
    if !targets.is_empty() {
        return Err(err(format!(
            "become_monarch expects 0 target requirements, got {}",
            targets.len()
        )));
    }
    match str_field(map, "player") {
        Some("$controller") => Ok(Operation::AcquireMonarch {
            recipient: RecipientRef::Controller,
        }),
        Some(other) => Err(err(format!(
            "become_monarch unsupported player binding `{other}` (only `$controller` is lowered)"
        ))),
        None => Err(err("become_monarch field `player` must be a string")),
    }
}

/// Lower `explore` into [`Operation::Library`] with [`LibraryInstruction::Explore`].
///
/// Extends the `instructions::lower_explore` contract to also admit the dominant
/// mined corpus binding `card: "$source.zone_object"` (22/23 blocked findings,
/// 15 directly blocked by the closed binding check on `permanent.enter.self`).
pub(super) fn lower_explore(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 4 {
        return Err(err("explore requires schema version 4+"));
    }
    require_event_zone_in(ctx, EXPLORE_EVENTS)?;

    if map.contains_key("entry_explore_subject") {
        return Err(err(
            "explore with `entry_explore_subject` (`$context.card`) is not yet representable on LibraryInstruction::Explore",
        ));
    }

    if exact_keys(map, &["op", "player", "card"]) {
        let player = str_field(map, "player");
        let card = str_field(map, "card");
        if player == Some("$source.controller")
            && matches!(card, Some("$source") | Some("$source.zone_object"))
        {
            return Ok(Operation::Library {
                instruction: LibraryInstruction::Explore { target: None },
            });
        }
        if player == Some("$target.controller.0")
            && card == Some("$target.0")
            && is_creature_target_list(targets)
        {
            return Ok(Operation::Library {
                instruction: LibraryInstruction::Explore { target: Some(0) },
            });
        }
    }

    Err(err(
        "explore shape or target binding is outside the closed LibraryInstruction::Explore contract",
    ))
}

fn is_permanent_untap_target(target: &TargetRequirement) -> bool {
    target.is_battlefield_object()
}

/// Lower closed `untap_targets` (`{"op": "untap_targets", "cards": "$targets",
/// "maximum_targets": N}`) into [`Operation::UntapTarget`] (1 slot) or
/// [`Operation::Sequence`] of [`Operation::UntapTarget`] (2..=N slots).
///
/// Corpus audit (wave 6): 20/21 blocked `untap_targets` findings share this
/// exact 3-key shape; `grouped_controller_tap_state_version` (Teferi, Who Slows
/// the Sunset) fails closed.
pub(super) fn lower_untap_targets(
    _ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if map.contains_key("grouped_controller_tap_state_version") {
        return Err(err(
            "untap_targets with `grouped_controller_tap_state_version` is outside the closed Operation::UntapTarget contract",
        ));
    }
    require_exact_keys("untap_targets", map, &["op", "cards", "maximum_targets"])?;
    if str_field(map, "cards") != Some("$targets") {
        return Err(err("untap_targets requires `cards: \"$targets\"`"));
    }
    let max_targets = map
        .get("maximum_targets")
        .and_then(Value::as_u64)
        .filter(|&n| n >= 1)
        .ok_or_else(|| err("untap_targets requires positive integer `maximum_targets`"))?;
    let max_usize = usize::try_from(max_targets)
        .map_err(|_| err("untap_targets `maximum_targets` overflows usize"))?;
    if targets.is_empty() || targets.len() > max_usize {
        return Err(err(format!(
            "untap_targets target count {} is outside 1..={max_usize}",
            targets.len()
        )));
    }
    if targets.len() > usize::from(u8::MAX) {
        return Err(err("untap_targets target count exceeds u8 slot range"));
    }
    if !targets.iter().all(is_permanent_untap_target) {
        return Err(err(
            "untap_targets requires permanent target requirements only",
        ));
    }
    if targets.len() == 1 {
        return Ok(Operation::UntapTarget { target: 0 });
    }
    let body = (0..targets.len() as u8)
        .map(|slot| Operation::UntapTarget { target: slot })
        .collect();
    Ok(Operation::Sequence { body })
}

// ============================================================================
// Fail-closed gap handlers (no existing `Operation::*` variant)
// ============================================================================

/// Standalone `fight` opcode — fails closed (canonical corpus uses
/// `creature_power_damage` with `kind: "fight"`).
pub(super) fn lower_fight(
    _ctx: &LoweringContext<'_>,
    _map: &Map<String, Value>,
    _targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    Err(err(
        "standalone `fight` opcode is unsupported; use `creature_power_damage` with `kind: \"fight\"`",
    ))
}

/// Standalone `bite` opcode — fails closed (canonical corpus uses
/// `creature_power_damage` with `kind: \"bite\"`; riders `source_lki`,
/// `recipient_is_original_source`, and `power_multiplier` are also unlowered).
pub(super) fn lower_bite(
    _ctx: &LoweringContext<'_>,
    _map: &Map<String, Value>,
    _targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    Err(err(
        "standalone `bite` opcode is unsupported; use `creature_power_damage` with `kind: \"bite\"`",
    ))
}

/// Lower plain `goad` (CR 701.38) into [`Operation::Goad`].
///
/// Admits schema v6+, single creature target bound as `card: "$target.0"`,
/// with optional boolean `rest_of_game` (default `false`) and optional
/// `schema_version: 2`. Keeps `following_declaration_rule`,
/// `watched_combat_draw_version`, `attack_history_targets`, and `predicate`
/// riders failing closed.
pub(super) fn lower_goad(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if map.contains_key("following_declaration_rule") {
        return Err(err(
            "goad with `following_declaration_rule` is outside the closed Operation::Goad contract (CR 701.38)",
        ));
    }
    if map.contains_key("watched_combat_draw_version") {
        return Err(err(
            "goad with `watched_combat_draw_version` is outside the closed Operation::Goad contract (CR 701.38)",
        ));
    }
    if map.contains_key("attack_history_targets") {
        return Err(err(
            "goad with `attack_history_targets` is outside the closed Operation::Goad contract (CR 701.38)",
        ));
    }
    if map.contains_key("predicate") {
        return Err(err(
            "predicate-scoped goad is outside the closed Operation::Goad contract (CR 701.38)",
        ));
    }
    if ctx.schema_version < 6 {
        return Err(err("goad requires schema version 6+"));
    }
    let allowed_keys = ["op", "card", "rest_of_game", "schema_version"];
    if !map.keys().all(|k| allowed_keys.contains(&k.as_str())) || !map.contains_key("card") {
        return Err(err(format!(
            "goad has unexpected fields: got {:?}, expected [\"op\", \"card\"] (with optional \"rest_of_game\", \"schema_version\": 2)",
            map.keys().collect::<BTreeSet<_>>()
        )));
    }
    if let Some(sv) = map.get("schema_version") {
        if sv.as_u64() != Some(2) {
            return Err(err(
                "goad optional `schema_version` must be integer 2",
            ));
        }
    }
    let rest_of_game = match map.get("rest_of_game") {
        None => false,
        Some(value) => value
            .as_bool()
            .ok_or_else(|| err("goad field `rest_of_game` must be a boolean"))?,
    };
    if str_field(map, "card") != Some("$target.0") {
        return Err(err("goad requires `card: \"$target.0\"`"));
    }
    if !is_creature_target_list(targets) {
        return Err(err("goad requires exactly 1 creature target requirement"));
    }
    Ok(Operation::Goad {
        target: 0,
        rest_of_game,
    })
}

/// Lower plain `detain` / `detain_permanents` (CR 701.29) into
/// [`Operation::Detain`] (single) or [`Operation::Sequence`] of
/// [`Operation::Detain`] (multi).
///
/// Admits schema v6+ with either:
/// - `{"op": "detain" | "detain_permanents", "card": "$target.0"}` (single
///   permanent target), or
/// - `{"op": "detain_permanents", "cards": "$targets", "schema_version": 1}`
///   (1..=u8::MAX battlefield permanent targets — matches 10/11 corpus shapes).
/// Keeps `maximum_mana_value` and non-plain shapes failing closed.
pub(super) fn lower_detain(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if map.contains_key("maximum_mana_value") {
        return Err(err(
            "detain_permanents with `maximum_mana_value` is outside the closed Operation::Detain contract (CR 701.29)",
        ));
    }
    if ctx.schema_version < 6 {
        return Err(err("detain requires schema version 6+"));
    }
    if exact_keys(map, &["op", "cards", "schema_version"]) {
        if map.get("schema_version").and_then(Value::as_u64) != Some(1) {
            return Err(err("detain_permanents requires `schema_version: 1`"));
        }
        if str_field(map, "cards") != Some("$targets") {
            return Err(err("detain_permanents requires `cards: \"$targets\"`"));
        }
        if targets.is_empty() || targets.len() > usize::from(u8::MAX) {
            return Err(err(format!(
                "detain_permanents target count {} is outside 1..={}",
                targets.len(),
                u8::MAX
            )));
        }
        if !targets.iter().all(TargetRequirement::is_battlefield_object) {
            return Err(err(
                "detain_permanents requires battlefield permanent target requirements only",
            ));
        }
        if targets.len() == 1 {
            return Ok(Operation::Detain { target: 0 });
        }
        let body = (0..targets.len() as u8)
            .map(|slot| Operation::Detain { target: slot })
            .collect();
        return Ok(Operation::Sequence { body });
    }
    require_exact_keys("detain", map, &["op", "card"])?;
    if str_field(map, "card") != Some("$target.0") {
        return Err(err("detain requires `card: \"$target.0\"`"));
    }
    if !is_permanent_target_list(targets) {
        return Err(err("detain requires exactly 1 permanent target requirement"));
    }
    Ok(Operation::Detain { target: 0 })
}

/// `connive` (CR 701.47) — fails closed until a native `Operation::Connive`
/// variant exists.
pub(super) fn lower_connive(
    _ctx: &LoweringContext<'_>,
    _map: &Map<String, Value>,
    _targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    Err(err(
        "connive has no native Operation variant (requires draw N, discard N, +1/+1 counter per nonland discarded, CR 701.47)",
    ))
}

/// Lower plain `manifest` / `manifest_card` (CR 701.34) into
/// [`Operation::ManifestTop`].
///
/// Admits schema v6+, `mode == "top"`, `player == "$controller"`, and no
/// targets. Keeps `dread`, `death_counter_count`, and attachment/aura/counter
/// riders failing closed.
pub(super) fn lower_manifest(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if map.contains_key("manifest_attachment_version") {
        return Err(err(
            "manifest_card with `manifest_attachment_version` is outside the closed Operation::ManifestTop contract (CR 701.34/701.58)",
        ));
    }
    if map.contains_key("manifest_aura_version") {
        return Err(err(
            "manifest_card with `manifest_aura_version` is outside the closed Operation::ManifestTop contract (CR 701.34)",
        ));
    }
    if map.contains_key("manifest_result_counters") {
        return Err(err(
            "manifest_card with `manifest_result_counters` is outside the closed Operation::ManifestTop contract (CR 701.34)",
        ));
    }
    match str_field(map, "mode") {
        Some("dread") => {
            return Err(err(
                "manifest_dread (`manifest_card` mode=\"dread\") is outside the closed Operation::ManifestTop contract (CR 701.58)",
            ));
        }
        Some("death_counter_count") => {
            return Err(err(
                "manifest_card mode=\"death_counter_count\" is outside the closed Operation::ManifestTop contract (CR 701.34)",
            ));
        }
        Some("top") => {}
        _ => {
            return Err(err(
                "manifest requires `mode: \"top\"` for Operation::ManifestTop (CR 701.34)",
            ));
        }
    }
    if ctx.schema_version < 6 {
        return Err(err("manifest requires schema version 6+"));
    }
    require_exact_keys("manifest", map, &["op", "mode", "player"])?;
    if str_field(map, "player") != Some("$controller") {
        return Err(err("manifest requires `player: \"$controller\"`"));
    }
    if !targets.is_empty() {
        return Err(err(format!(
            "manifest expects 0 target requirements, got {}",
            targets.len()
        )));
    }
    Ok(Operation::ManifestTop)
}

/// `manifest_dread` (CR 701.58) — fails closed until a native
/// `Operation::ManifestDread` variant exists.
pub(super) fn lower_manifest_dread(
    _ctx: &LoweringContext<'_>,
    _map: &Map<String, Value>,
    _targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    Err(err(
        "manifest_dread has no native Operation variant (CR 701.58)",
    ))
}

/// `cloak` (CR 701.59) — fails closed until a native `Operation::Cloak`
/// instruction variant exists.
pub(super) fn lower_cloak(
    _ctx: &LoweringContext<'_>,
    _map: &Map<String, Value>,
    _targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    Err(err(
        "cloak instruction has no native Operation variant (requires face-down 2/2 with ward {2}, CR 701.59)",
    ))
}

/// `extra_combat` — fails closed until a native `Operation::ExtraCombat`
/// variant exists.
pub(super) fn lower_extra_combat(
    _ctx: &LoweringContext<'_>,
    _map: &Map<String, Value>,
    _targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    Err(err(
        "extra_combat has no native Operation variant (only `Operation::ExtraTurn` exists)",
    ))
}

/// `untap_and_extra_combat` — fails closed until a native
/// `Operation::ExtraCombat` variant exists.
pub(super) fn lower_untap_and_extra_combat(
    _ctx: &LoweringContext<'_>,
    _map: &Map<String, Value>,
    _targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    Err(err(
        "untap_and_extra_combat has no native Operation variant (extra combat scheduling is unrepresented)",
    ))
}

/// `remove_from_combat` (CR 506.4) — fails closed until a native
/// `Operation::RemoveFromCombat` variant exists.
pub(super) fn lower_remove_from_combat(
    _ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    _targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if map.contains_key("untap") {
        return Err(err(
            "remove_from_combat with `untap` rider has no native Operation variant (CR 506.4)",
        ));
    }
    Err(err(
        "remove_from_combat has no native Operation variant (CR 506.4)",
    ))
}

/// Lower plain `suspect` / `suspect_permanent` (CR 701.60) into
/// [`Operation::Suspect`] (single) or [`Operation::Sequence`] of
/// [`Operation::Suspect`] (multi).
///
/// Admits schema v6+ with either:
/// - `{"op": "suspect" | "suspect_permanent", "card": "$target.0"}` (single
///   creature target), or
/// - `{"op": "suspect_permanent", "cards": "$targets"}` (1..=u8::MAX creature
///   targets).
/// Keeps `clear`, `$source.zone_object`, `$target_group.*`, and non-plain
/// shapes failing closed.
pub(super) fn lower_suspect(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if map.contains_key("clear") {
        return Err(err(
            "suspect_permanent with `clear` is outside the closed Operation::Suspect contract (CR 701.60)",
        ));
    }
    if ctx.schema_version < 6 {
        return Err(err("suspect requires schema version 6+"));
    }
    if exact_keys(map, &["op", "cards"]) {
        if str_field(map, "cards") != Some("$targets") {
            return Err(err("suspect_permanent requires `cards: \"$targets\"`"));
        }
        if targets.is_empty() || targets.len() > usize::from(u8::MAX) {
            return Err(err(format!(
                "suspect_permanent target count {} is outside 1..={}",
                targets.len(),
                u8::MAX
            )));
        }
        if !targets
            .iter()
            .all(|t| is_creature_target_list(std::slice::from_ref(t)))
        {
            return Err(err(
                "suspect_permanent requires creature target requirements only",
            ));
        }
        if targets.len() == 1 {
            return Ok(Operation::Suspect { target: 0 });
        }
        let body = (0..targets.len() as u8)
            .map(|slot| Operation::Suspect { target: slot })
            .collect();
        return Ok(Operation::Sequence { body });
    }
    require_exact_keys("suspect", map, &["op", "card"])?;
    if str_field(map, "card") != Some("$target.0") {
        return Err(err("suspect requires `card: \"$target.0\"`"));
    }
    if !is_creature_target_list(targets) {
        return Err(err("suspect requires exactly 1 creature target requirement"));
    }
    Ok(Operation::Suspect { target: 0 })
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::game::lowering::input::{AbilityIR, CardProgram, CardRecord, FaceIR};
    use serde_json::json;

    fn make_ctx_data(event: &str, zone: &str, effects: Vec<Value>) -> (CardRecord, CardProgram) {
        let ability = AbilityIR {
            key: "a1".to_string(),
            ability_id: "a1".to_string(),
            event: event.to_string(),
            active_zone: zone.to_string(),
            destination: (event == "resolve").then(|| "graveyard".to_string()),
            trust_level: "trusted".to_string(),
            capability_dependencies: Vec::new(),
            coverage: vec!["generated_oracle_ir".to_string()],
            effects,
            provenance: json!({ "face_id": "front" }),
            ..Default::default()
        };
        let type_line = if event == "resolve" {
            "Sorcery"
        } else {
            "Creature"
        }
        .to_string();
        let record = CardRecord {
            oracle_id: "card-w9".to_string(),
            name: "Test Card".to_string(),
            layout: "normal".to_string(),
            type_line: type_line.clone(),
            mana_cost: Some("{2}{W}".to_string()),
            commander_legal: true,
            ..Default::default()
        };
        let face = FaceIR {
            face_id: "front".to_string(),
            name: "Test Card".to_string(),
            type_line,
            mana_cost: Some("{2}{W}".to_string()),
            oracle_text: String::new(),
            oracle_text_hash: None,
            power: None,
            toughness: None,
            loyalty: None,
            defense: None,
            colors: Vec::new(),
            color_indicator: None,
            keywords: Vec::new(),
            produced_mana: Vec::new(),
            layout: None,
            side: None,
        };
        let program = CardProgram {
            oracle_id: "card-w9".to_string(),
            oracle_source_hash: "0".repeat(64),
            rulings_source_hash: "0".repeat(64),
            fingerprint: "0".repeat(64),
            trust_level: "trusted".to_string(),
            faces: vec![face],
            abilities: vec![ability],
            ..Default::default()
        };
        (record, program)
    }

    type Handler = fn(
        &LoweringContext<'_>,
        &Map<String, Value>,
        &[TargetRequirement],
        &mut Vec<TokenDefinition>,
    ) -> LoweringResult<Operation>;

    fn run_handler(
        handler: Handler,
        schema_version: u16,
        event: &str,
        zone: &str,
        effect: Value,
        targets: &[TargetRequirement],
    ) -> LoweringResult<Operation> {
        let (record, program) = make_ctx_data(event, zone, vec![effect.clone()]);
        let base = LoweringContext::new(&record, &program, schema_version);
        let ctx = base
            .for_ability(&program.abilities[0])
            .unwrap()
            .for_instruction(0);
        let map = effect.as_object().unwrap();
        let mut derivatives = Vec::new();
        handler(&ctx, map, targets, &mut derivatives)
    }

    #[test]
    fn lowers_become_monarch_controller() {
        let op = run_handler(
            lower_become_monarch,
            6,
            "permanent.enter.self",
            "battlefield",
            json!({ "op": "become_monarch", "player": "$controller" }),
            &[],
        )
        .expect("become_monarch for $controller should lower");
        assert_eq!(
            op,
            Operation::AcquireMonarch {
                recipient: RecipientRef::Controller,
            }
        );
    }

    #[test]
    fn become_monarch_fails_closed_on_schema_or_binding() {
        assert!(run_handler(
            lower_become_monarch,
            5,
            "permanent.enter.self",
            "battlefield",
            json!({ "op": "become_monarch", "player": "$controller" }),
            &[],
        )
        .is_err());

        assert!(run_handler(
            lower_become_monarch,
            6,
            "permanent.enter.self",
            "battlefield",
            json!({ "op": "become_monarch", "player": "$target.0" }),
            &[],
        )
        .is_err());

        assert!(run_handler(
            lower_become_monarch,
            6,
            "permanent.enter.self",
            "battlefield",
            json!({ "op": "become_monarch", "player": "$controller", "extra": true }),
            &[],
        )
        .is_err());

        assert!(run_handler(
            lower_become_monarch,
            6,
            "permanent.enter.self",
            "battlefield",
            json!({ "op": "become_monarch", "player": "$controller" }),
            &[TargetRequirement::Creature],
        )
        .is_err());
    }

    #[test]
    fn lowers_explore_source_and_zone_object_and_target() {
        for card in ["$source", "$source.zone_object"] {
            let op = run_handler(
                lower_explore,
                6,
                "permanent.enter.self",
                "battlefield",
                json!({
                    "op": "explore",
                    "player": "$source.controller",
                    "card": card,
                }),
                &[],
            )
            .unwrap_or_else(|e| panic!("explore with card={card} should lower: {e}"));
            assert_eq!(
                op,
                Operation::Library {
                    instruction: LibraryInstruction::Explore { target: None },
                }
            );
        }

        let targeted = run_handler(
            lower_explore,
            6,
            "resolve",
            "stack",
            json!({
                "op": "explore",
                "player": "$target.controller.0",
                "card": "$target.0",
            }),
            &[TargetRequirement::Creature],
        )
        .expect("targeted explore should lower");
        assert_eq!(
            targeted,
            Operation::Library {
                instruction: LibraryInstruction::Explore { target: Some(0) },
            }
        );
    }

    #[test]
    fn lowers_self_explore_with_ability_targets_deadeye_tracker_shape() {
        let op = run_handler(
            lower_explore,
            6,
            "activate",
            "battlefield",
            json!({
                "op": "explore",
                "player": "$source.controller",
                "card": "$source",
            }),
            &[TargetRequirement::Creature, TargetRequirement::Creature],
        )
        .expect("self-explore should lower even when earlier clauses declare targets");
        assert_eq!(
            op,
            Operation::Library {
                instruction: LibraryInstruction::Explore { target: None },
            }
        );
    }

    #[test]
    fn lowers_untap_targets_single_and_sequence_and_fails_closed() {
        let single = run_handler(
            lower_untap_targets,
            6,
            "resolve",
            "stack",
            json!({
                "op": "untap_targets",
                "cards": "$targets",
                "maximum_targets": 1,
            }),
            &[TargetRequirement::Creature],
        )
        .expect("single untap_targets should lower to UntapTarget");
        assert_eq!(single, Operation::UntapTarget { target: 0 });

        let multi = run_handler(
            lower_untap_targets,
            6,
            "activate",
            "battlefield",
            json!({
                "op": "untap_targets",
                "cards": "$targets",
                "maximum_targets": 4,
            }),
            &[TargetRequirement::Creature, TargetRequirement::Planeswalker],
        )
        .expect("multi untap_targets should lower to Sequence of UntapTarget");
        assert_eq!(
            multi,
            Operation::Sequence {
                body: vec![
                    Operation::UntapTarget { target: 0 },
                    Operation::UntapTarget { target: 1 },
                ],
            }
        );

        assert!(run_handler(
            lower_untap_targets,
            6,
            "activate",
            "battlefield",
            json!({
                "op": "untap_targets",
                "grouped_controller_tap_state_version": 1,
            }),
            &[],
        )
        .unwrap_err()
        .message
        .contains("grouped_controller_tap_state_version"));

        assert!(run_handler(
            lower_untap_targets,
            6,
            "resolve",
            "stack",
            json!({
                "op": "untap_targets",
                "cards": "$targets",
                "maximum_targets": 1,
            }),
            &[TargetRequirement::Player],
        )
        .is_err());

        assert!(run_handler(
            lower_untap_targets,
            6,
            "resolve",
            "stack",
            json!({
                "op": "untap_targets",
                "cards": "$targets",
                "maximum_targets": 1,
            }),
            &[TargetRequirement::Creature, TargetRequirement::Creature],
        )
        .is_err());
    }

    #[test]
    fn explore_fails_closed_on_entry_explore_subject() {
        let err = run_handler(
            lower_explore,
            6,
            "permanent.enter.self",
            "battlefield",
            json!({
                "op": "explore",
                "player": "$controller",
                "card": "$context.card",
                "entry_explore_subject": 1,
            }),
            &[],
        )
        .unwrap_err();
        assert!(err.message.contains("entry_explore_subject"));
    }

    #[test]
    fn lowers_goad_detain_suspect_manifest_top_plain_shapes() {
        assert_eq!(
            run_handler(
                lower_goad,
                6,
                "resolve",
                "stack",
                json!({ "op": "goad", "card": "$target.0" }),
                &[TargetRequirement::Creature],
            )
            .expect("plain goad should lower"),
            Operation::Goad {
                target: 0,
                rest_of_game: false,
            }
        );

        assert_eq!(
            run_handler(
                lower_goad,
                6,
                "resolve",
                "stack",
                json!({ "op": "goad", "card": "$target.0", "rest_of_game": true }),
                &[TargetRequirement::Creature],
            )
            .expect("goad rest_of_game should lower"),
            Operation::Goad {
                target: 0,
                rest_of_game: true,
            }
        );

        assert_eq!(
            run_handler(
                lower_detain,
                6,
                "resolve",
                "stack",
                json!({ "op": "detain", "card": "$target.0" }),
                &[TargetRequirement::Planeswalker],
            )
            .expect("plain detain should lower"),
            Operation::Detain { target: 0 }
        );

        assert_eq!(
            run_handler(
                lower_suspect,
                6,
                "resolve",
                "stack",
                json!({ "op": "suspect", "card": "$target.0" }),
                &[TargetRequirement::Creature],
            )
            .expect("plain suspect should lower"),
            Operation::Suspect { target: 0 }
        );

        assert_eq!(
            run_handler(
                lower_manifest,
                6,
                "resolve",
                "stack",
                json!({ "op": "manifest_card", "mode": "top", "player": "$controller" }),
                &[],
            )
            .expect("plain manifest top should lower"),
            Operation::ManifestTop
        );
    }

    #[test]
    fn lowers_goad_v2_detain_targets_and_suspect_targets_corpus_shapes() {
        // goad schema_version=2 (Alela, Karazikar, Grenzo, etc.)
        assert_eq!(
            run_handler(
                lower_goad,
                6,
                "resolve",
                "stack",
                json!({ "op": "goad", "card": "$target.0", "schema_version": 2 }),
                &[TargetRequirement::Creature],
            )
            .expect("goad schema_version=2 should lower"),
            Operation::Goad {
                target: 0,
                rest_of_game: false,
            }
        );

        // detain_permanents single & multi target (Lyev Skyknight, Archon of the Triumvirate)
        assert_eq!(
            run_handler(
                lower_detain,
                6,
                "permanent.enter.self",
                "battlefield",
                json!({ "op": "detain_permanents", "cards": "$targets", "schema_version": 1 }),
                &[TargetRequirement::Creature],
            )
            .expect("single detain_permanents should lower"),
            Operation::Detain { target: 0 }
        );
        assert_eq!(
            run_handler(
                lower_detain,
                6,
                "creature.attacks",
                "battlefield",
                json!({ "op": "detain_permanents", "cards": "$targets", "schema_version": 1 }),
                &[TargetRequirement::Creature, TargetRequirement::Planeswalker],
            )
            .expect("multi detain_permanents should lower to Sequence"),
            Operation::Sequence {
                body: vec![
                    Operation::Detain { target: 0 },
                    Operation::Detain { target: 1 },
                ],
            }
        );

        // suspect_permanent cards="$targets" (Rune-Brand Juggler, Absolving Lammasu, J. Jonah Jameson)
        assert_eq!(
            run_handler(
                lower_suspect,
                6,
                "resolve",
                "stack",
                json!({ "op": "suspect_permanent", "cards": "$targets" }),
                &[TargetRequirement::Creature],
            )
            .expect("single suspect_permanent cards=$targets should lower"),
            Operation::Suspect { target: 0 }
        );
        assert_eq!(
            run_handler(
                lower_suspect,
                6,
                "resolve",
                "stack",
                json!({ "op": "suspect_permanent", "cards": "$targets" }),
                &[TargetRequirement::Creature, TargetRequirement::Creature],
            )
            .expect("multi suspect_permanent cards=$targets should lower to Sequence"),
            Operation::Sequence {
                body: vec![
                    Operation::Suspect { target: 0 },
                    Operation::Suspect { target: 1 },
                ],
            }
        );

        // Adjacent rejects
        assert!(run_handler(
            lower_goad,
            6,
            "resolve",
            "stack",
            json!({ "op": "goad", "card": "$target.0", "schema_version": 3 }),
            &[TargetRequirement::Creature],
        )
        .is_err());
        assert!(run_handler(
            lower_goad,
            6,
            "resolve",
            "stack",
            json!({ "op": "goad", "cards": "$targets", "attack_history_targets": 1 }),
            &[TargetRequirement::Creature],
        )
        .is_err());
        assert!(run_handler(
            lower_detain,
            6,
            "resolve",
            "stack",
            json!({ "op": "detain_permanents", "cards": "$targets", "schema_version": 2 }),
            &[TargetRequirement::Creature],
        )
        .is_err());
        assert!(run_handler(
            lower_detain,
            6,
            "resolve",
            "stack",
            json!({ "op": "detain_permanents", "cards": "$targets", "schema_version": 1 }),
            &[TargetRequirement::Player],
        )
        .is_err());
        assert!(run_handler(
            lower_suspect,
            6,
            "resolve",
            "stack",
            json!({ "op": "suspect_permanent", "cards": "$targets" }),
            &[TargetRequirement::Planeswalker],
        )
        .is_err());
        assert!(run_handler(
            lower_suspect,
            6,
            "resolve",
            "stack",
            json!({ "op": "suspect_permanent", "cards": "$targets" }),
            &[],
        )
        .is_err());
    }

    #[test]
    fn goad_detain_suspect_manifest_fail_closed_on_riders_schema_or_targets() {
        // Schema < 6
        assert!(run_handler(
            lower_goad,
            5,
            "resolve",
            "stack",
            json!({ "op": "goad", "card": "$target.0" }),
            &[TargetRequirement::Creature],
        )
        .is_err());
        assert!(run_handler(
            lower_detain,
            5,
            "resolve",
            "stack",
            json!({ "op": "detain", "card": "$target.0" }),
            &[TargetRequirement::Creature],
        )
        .is_err());
        assert!(run_handler(
            lower_suspect,
            5,
            "resolve",
            "stack",
            json!({ "op": "suspect", "card": "$target.0" }),
            &[TargetRequirement::Creature],
        )
        .is_err());
        assert!(run_handler(
            lower_manifest,
            5,
            "resolve",
            "stack",
            json!({ "op": "manifest_card", "mode": "top", "player": "$controller" }),
            &[],
        )
        .is_err());

        // Wrong target shape
        assert!(run_handler(
            lower_goad,
            6,
            "resolve",
            "stack",
            json!({ "op": "goad", "card": "$target.0" }),
            &[TargetRequirement::Planeswalker],
        )
        .is_err());
        assert!(run_handler(
            lower_detain,
            6,
            "resolve",
            "stack",
            json!({ "op": "detain", "card": "$target.0" }),
            &[TargetRequirement::Player],
        )
        .is_err());
        assert!(run_handler(
            lower_suspect,
            6,
            "resolve",
            "stack",
            json!({ "op": "suspect", "card": "$target.0" }),
            &[TargetRequirement::Planeswalker],
        )
        .is_err());
        assert!(run_handler(
            lower_manifest,
            6,
            "resolve",
            "stack",
            json!({ "op": "manifest_card", "mode": "top", "player": "$controller" }),
            &[TargetRequirement::Creature],
        )
        .is_err());

        // Non-bool rest_of_game & rider keys
        assert!(run_handler(
            lower_goad,
            6,
            "resolve",
            "stack",
            json!({ "op": "goad", "card": "$target.0", "rest_of_game": "yes" }),
            &[TargetRequirement::Creature],
        )
        .is_err());
        assert!(run_handler(
            lower_goad,
            6,
            "resolve",
            "stack",
            json!({ "op": "goad", "card": "$target.0", "watched_combat_draw_version": 1 }),
            &[TargetRequirement::Creature],
        )
        .is_err());
        assert!(run_handler(
            lower_manifest,
            6,
            "resolve",
            "stack",
            json!({ "op": "manifest_card", "mode": "top", "player": "$controller", "manifest_attachment_version": 1 }),
            &[],
        )
        .is_err());
        assert!(run_handler(
            lower_manifest,
            6,
            "resolve",
            "stack",
            json!({ "op": "manifest_card", "mode": "top", "player": "$controller", "manifest_aura_version": 1 }),
            &[],
        )
        .is_err());
        assert!(run_handler(
            lower_manifest,
            6,
            "resolve",
            "stack",
            json!({ "op": "manifest_card", "mode": "top", "player": "$controller", "manifest_result_counters": [] }),
            &[],
        )
        .is_err());
        assert!(run_handler(
            lower_manifest,
            6,
            "resolve",
            "stack",
            json!({ "op": "manifest_card", "mode": "top", "player": "$target.0" }),
            &[],
        )
        .is_err());
    }

    #[test]
    fn unrepresented_combat_and_keyword_ops_fail_closed() {
        let cases: &[(&str, Handler, Value)] = &[
            ("fight", lower_fight, json!({ "op": "fight" })),
            ("bite", lower_bite, json!({ "op": "bite" })),
            (
                "goad_untargeted",
                lower_goad,
                json!({ "op": "goad", "card": "$target.0" }),
            ),
            (
                "goad_rule",
                lower_goad,
                json!({
                    "op": "goad",
                    "predicate": {},
                    "following_declaration_rule": { "restriction": "cant_block" }
                }),
            ),
            (
                "detain",
                lower_detain,
                json!({ "op": "detain_permanents", "cards": "$targets", "schema_version": 1 }),
            ),
            (
                "detain_mv",
                lower_detain,
                json!({ "op": "detain_permanents", "maximum_mana_value": 4, "schema_version": 1 }),
            ),
            (
                "connive",
                lower_connive,
                json!({
                    "op": "connive",
                    "card": "$source",
                    "player": "$source.connive_controller",
                    "spec": { "count": 1, "schema_version": 1 }
                }),
            ),
            (
                "manifest_dread_mode",
                lower_manifest,
                json!({ "op": "manifest_card", "mode": "dread", "player": "$controller" }),
            ),
            (
                "manifest_death_counter",
                lower_manifest,
                json!({ "op": "manifest_card", "mode": "death_counter_count", "player": "$controller" }),
            ),
            (
                "manifest_dread",
                lower_manifest_dread,
                json!({ "op": "manifest_dread" }),
            ),
            ("cloak", lower_cloak, json!({ "op": "cloak" })),
            (
                "extra_combat",
                lower_extra_combat,
                json!({ "op": "extra_combat" }),
            ),
            (
                "untap_and_extra_combat",
                lower_untap_and_extra_combat,
                json!({ "op": "untap_and_extra_combat" }),
            ),
            (
                "remove_from_combat",
                lower_remove_from_combat,
                json!({ "op": "remove_from_combat", "card": "$target.0" }),
            ),
            (
                "remove_from_combat_untap",
                lower_remove_from_combat,
                json!({ "op": "remove_from_combat", "card": "$target.0", "untap": "after" }),
            ),
            (
                "suspect",
                lower_suspect,
                json!({ "op": "suspect_permanent", "cards": "$target_group.clause_1" }),
            ),
            (
                "suspect_clear",
                lower_suspect,
                json!({ "op": "suspect_permanent", "clear": "suspected_creatures" }),
            ),
        ];

        for (label, handler, effect) in cases {
            let res = run_handler(
                *handler,
                6,
                "resolve",
                "stack",
                effect.clone(),
                &[],
            );
            assert!(res.is_err(), "{label} should fail closed");
        }
    }
}
