//! Wave 9 standalone lowering helpers for combat and keyword-action opcodes.
//!
//! Covers every opcode audited from `np_project_v6_wave5/results.jsonl` and
//! `corpus_enriched_jsonl`:
//! - **Lowered on existing `Operation::*` variants**:
//!   - `become_monarch` (`50` blocked findings, `43` direct opcode blocks) ->
//!     [`Operation::AcquireMonarch`] for `player == "$controller"` (schema v6+)
//!   - `explore` (`23` blocked findings, `15` direct binding blocks) ->
//!     [`Operation::Library`] with [`LibraryInstruction::Explore`] for both
//!     `$source` and `$source.zone_object` (self) and `$target.0` (targeted creature)
//! - **Explicitly fail-closed with exact gap diagnostics** (no closed `Operation::*`
//!   variant exists yet):
//!   - `fight`, `bite` (canonical corpus uses `creature_power_damage`)
//!   - `goad` (`28` blocked findings, `17` direct opcode blocks)
//!   - `detain` / `detain_permanents` (`8` direct `detain_permanents` blocks)
//!   - `connive` (`32` blocked findings, `29` direct opcode blocks)
//!   - `manifest` / `manifest_card` (`36` direct `manifest_card` blocks)
//!   - `manifest_dread` (encoded as `manifest_card` with `mode: "dread"`)
//!   - `cloak` (cast permission lives in `face_down.rs`; no instruction op)
//!   - `extra_combat`, `untap_and_extra_combat` (encoded via `extra_combat_after_untap`)
//!   - `remove_from_combat` (`3` blocked findings, `2` direct opcode blocks)
//!   - `suspect` / `suspect_permanent` (`11` direct `suspect_permanent` blocks)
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
use super::targets::is_creature_target_list;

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
            && targets.is_empty()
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

/// `goad` (CR 701.38) — fails closed until a native `Operation::Goad` designation
/// and goaded declaration rule exist.
pub(super) fn lower_goad(
    _ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    _targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if map.contains_key("following_declaration_rule") {
        return Err(err(
            "goad with `following_declaration_rule` has no native Operation variant (CR 701.38)",
        ));
    }
    if map.contains_key("watched_combat_draw_version") {
        return Err(err(
            "goad with `watched_combat_draw_version` has no native Operation variant (CR 701.38)",
        ));
    }
    if map.contains_key("predicate") {
        return Err(err(
            "predicate-scoped goad has no native Operation variant (CR 701.38)",
        ));
    }
    Err(err(
        "goad has no native Operation variant (requires must-attack and cannot-attack-goader designation, CR 701.38)",
    ))
}

/// `detain` / `detain_permanents` (CR 701.35) — fails closed until a native
/// `Operation::Detain` variant exists.
pub(super) fn lower_detain(
    _ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    _targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if map.contains_key("maximum_mana_value") {
        return Err(err(
            "detain_permanents with `maximum_mana_value` has no native Operation variant (CR 701.35)",
        ));
    }
    Err(err(
        "detain has no native Operation variant (requires cant-attack/cant-block/cant-activate until next turn, CR 701.35)",
    ))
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

/// `manifest` / `manifest_card` (CR 701.34) — fails closed until a native
/// `Operation::Manifest` variant exists.
pub(super) fn lower_manifest(
    _ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    _targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if map.contains_key("manifest_attachment_version") {
        return Err(err(
            "manifest_card with `manifest_attachment_version` has no native Operation variant (CR 701.34/701.58)",
        ));
    }
    if map.contains_key("manifest_aura_version") {
        return Err(err(
            "manifest_card with `manifest_aura_version` has no native Operation variant (CR 701.34)",
        ));
    }
    if map.contains_key("manifest_result_counters") {
        return Err(err(
            "manifest_card with `manifest_result_counters` has no native Operation variant (CR 701.34)",
        ));
    }
    match str_field(map, "mode") {
        Some("dread") => Err(err(
            "manifest_dread (`manifest_card` mode=\"dread\") has no native Operation variant (CR 701.58)",
        )),
        Some("death_counter_count") => Err(err(
            "manifest_card mode=\"death_counter_count\" has no native Operation variant (CR 701.34)",
        )),
        _ => Err(err(
            "manifest has no native Operation variant (requires face-down 2/2 entry and turn-up permission, CR 701.34)",
        )),
    }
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

/// `suspect` / `suspect_permanent` (CR 701.60) — fails closed until a native
/// `Operation::Suspect` variant exists.
pub(super) fn lower_suspect(
    _ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    _targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if map.contains_key("clear") {
        return Err(err(
            "suspect_permanent with `clear` has no native Operation variant (CR 701.60)",
        ));
    }
    Err(err(
        "suspect has no native Operation variant (requires suspected designation granting menace and cant-block, CR 701.60)",
    ))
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
    fn unrepresented_combat_and_keyword_ops_fail_closed() {
        let cases: &[(&str, Handler, Value)] = &[
            ("fight", lower_fight, json!({ "op": "fight" })),
            ("bite", lower_bite, json!({ "op": "bite" })),
            (
                "goad",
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
                "manifest_top",
                lower_manifest,
                json!({ "op": "manifest_card", "mode": "top", "player": "$controller" }),
            ),
            (
                "manifest_dread_mode",
                lower_manifest,
                json!({ "op": "manifest_card", "mode": "dread", "player": "$controller" }),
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
