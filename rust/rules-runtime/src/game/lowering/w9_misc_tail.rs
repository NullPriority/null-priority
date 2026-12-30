//! Wave 9 standalone misc-tail lowering helpers and ranked gap report.
//!
//! Mined from `master_queue_w5.json` (`P2_10_49`, `P3_2_9`, `P4_singleton_by_owner`),
//! `np_project_v6_wave5/results.jsonl`, and `corpus_enriched_jsonl` (77 blocks),
//! excluding opcodes already owned by:
//! - `counters_sets`
//! - `land_search`
//! - `tokens_batch`
//! - `scry_surveil_mill`
//! - `bounce_exile_destroy`
//! - `reanimate_gy`
//! - `combat_extra`
//! - `life_discard_draw`
//! - `hand_inspection`
//! - `copy_clone_phase`
//! - `damage_modifiers`
//!
//! ## Closed helpers provided here (matching `OPCODE_TABLE` handler signature)
//! - [`lower_become_monarch`]: `become_monarch` (51 corpus cards; P2 `d=33, s=6`)
//!   -> [`Operation::AcquireMonarch`] (already executed in `effects.rs`).
//! - [`lower_extra_turn_tail`]: `extra_turn` (34/39 3-key corpus cards; P2 `d=16, s=10`)
//!   -> [`Operation::ExtraTurn`] supporting both `$controller` (27 cards) and
//!   `$target.0` (6 cards).
//! - [`lower_misc_tail_fail_closed`]: descriptive fail-closed diagnostics for
//!   all unrepresented misc-tail opcodes so nothing silently drops semantics.
//!
//! ## Already lowered elsewhere (do NOT duplicate)
//! - `tempt_with_the_ring` -> `lowering/batch_ops.rs::lower_tempt_with_the_ring`
//! - `schedule_turn_skip` -> `lowering/instructions.rs::lower_skip_next_turn`
//! - `grant_cast_permission` (`additional_land_plays`) -> `lowering/instructions.rs::lower_grant_cast_permission`
//! - `search_named_library_or_graveyard` -> `lowering/move_ops.rs`
//! - `reveal_library_top_for` -> `lowering/instructions.rs`
//! - `choose_option` (generic 5/6-key) -> `lowering/choose_option.rs`
//! - `create_damage_prevention_shield` (Tier 1) -> `lowering/prevention.rs`
//! - `gain_control` (Phase 4a/4b) -> `lowering/gain_control.rs`
//! - `cascade` (stack trigger envelope) -> `lowering/triggers.rs`
//!
//! ## Ranked Gap Report (unrepresented misc-tail opcodes in P2/P3/P4)
//! See [`MISC_TAIL_GAP_REPORT`] for the full structured table ordered by
//! `(distinct DESC, solo DESC)`.

use serde_json::{Map, Value};

use crate::game::artifacts::action_targets::TargetRequirement;
use crate::game::artifacts::instruction::{Operation, RecipientRef};
use crate::game::artifacts::TokenDefinition;

use super::context::{LoweringContext, LoweringError, LoweringResult};

/// One ranked gap row mined from `master_queue_w5.json` and `corpus_enriched_jsonl`.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct MiscTailGap {
    pub opcode: &'static str,
    pub tier: &'static str,
    pub distinct: u32,
    pub solo: u32,
    pub corpus_cards: u32,
    pub owner: &'static str,
    pub blocker: &'static str,
}

/// Complete ranked gap report for remaining misc-tail opcodes NOT covered by
/// sibling waves or already-landed helpers, sorted by `(distinct DESC, solo DESC)`.
pub const MISC_TAIL_GAP_REPORT: &[MiscTailGap] = &[
    MiscTailGap {
        opcode: "create_compiled_emblem",
        tier: "P2_10_49",
        distinct: 38,
        solo: 0,
        corpus_cards: 56,
        owner: "lowering/instructions.rs",
        blocker: "requires Operation::CreateEmblem and emblem compiled-ability catalog admission",
    },
    MiscTailGap {
        opcode: "choose_damage_source",
        tier: "P2_10_49",
        distinct: 37,
        solo: 34,
        corpus_cards: 41,
        owner: "lowering/instructions.rs",
        blocker: "requires chosen-source binding on Operation::CreateDamagePreventionShield (Tier 3)",
    },
    MiscTailGap {
        opcode: "schedule_fixed_object_action",
        tier: "P2_10_49",
        distinct: 35,
        solo: 27,
        corpus_cards: 57,
        owner: "lowering/instructions.rs",
        blocker: "requires generic delayed fixed-object action payload beyond DelayedScheduleTiming",
    },
    MiscTailGap {
        opcode: "become_monarch",
        tier: "P2_10_49",
        distinct: 33,
        solo: 6,
        corpus_cards: 51,
        owner: "lowering/w9_misc_tail.rs",
        blocker: "CLOSED HERE via lower_become_monarch -> Operation::AcquireMonarch",
    },
    MiscTailGap {
        opcode: "choose_creature_type",
        tier: "P2_10_49",
        distinct: 32,
        solo: 31,
        corpus_cards: 35,
        owner: "lowering/instructions.rs",
        blocker: "requires chosen-designation state scope `creature_type` (CR 205.3m)",
    },
    MiscTailGap {
        opcode: "manifest_card",
        tier: "P2_10_49",
        distinct: 32,
        solo: 20,
        corpus_cards: 46,
        owner: "lowering/instructions.rs",
        blocker: "requires face-down manifest Operation + turn-face-up special action (CR 701.34)",
    },
    MiscTailGap {
        opcode: "move_if_in_zone",
        tier: "P2_10_49",
        distinct: 24,
        solo: 8,
        corpus_cards: 24,
        owner: "lowering/instructions.rs",
        blocker: "requires conditional zone-guard move Operation",
    },
    MiscTailGap {
        opcode: "earthbend_land",
        tier: "P2_10_49",
        distinct: 22,
        solo: 12,
        corpus_cards: 28,
        owner: "lowering/tokens.rs",
        blocker: "requires earthbend land-animation + delayed-return Operation",
    },
    MiscTailGap {
        opcode: "variable_library_selection",
        tier: "P2_10_49",
        distinct: 20,
        solo: 18,
        corpus_cards: 24,
        owner: "lowering/instructions.rs",
        blocker: "requires dynamic look_count AmountExpr on LibraryInstruction",
    },
    MiscTailGap {
        opcode: "reveal_until_library_selection",
        tier: "P2_10_49",
        distinct: 18,
        solo: 15,
        corpus_cards: 26,
        owner: "lowering/instructions.rs",
        blocker: "requires reveal-until predicate-group loop on LibraryInstruction",
    },
    MiscTailGap {
        opcode: "untap_targets",
        tier: "P2_10_49",
        distinct: 18,
        solo: 11,
        corpus_cards: 18,
        owner: "lowering/instructions.rs",
        blocker: "requires multi-target untap batch Operation (UntapTarget only takes one slot)",
    },
    MiscTailGap {
        opcode: "incubate",
        tier: "P2_10_49",
        distinct: 17,
        solo: 14,
        corpus_cards: 22,
        owner: "lowering/tokens.rs",
        blocker: "requires Incubator double-faced token derivative with {2}: Transform",
    },
    MiscTailGap {
        opcode: "choose_owner_library_position",
        tier: "P2_10_49",
        distinct: 17,
        solo: 12,
        corpus_cards: 21,
        owner: "lowering/instructions.rs",
        blocker: "requires interactive owner top/bottom library-position choice Operation",
    },
    MiscTailGap {
        opcode: "discover",
        tier: "P2_10_49",
        distinct: 16,
        solo: 9,
        corpus_cards: 24,
        owner: "lowering/instructions.rs",
        blocker: "requires discover exile-cast-or-hand Operation with mana-value threshold (CR 701.57)",
    },
    MiscTailGap {
        opcode: "extra_turn",
        tier: "P2_10_49",
        distinct: 16,
        solo: 10,
        corpus_cards: 39,
        owner: "lowering/w9_misc_tail.rs",
        blocker: "PARTIALLY CLOSED HERE (33/39 3-key $controller/$target.0); 5 cards need end-step-loss or spell-color-history extensions",
    },
    MiscTailGap {
        opcode: "look_top_shared_type_reveal",
        tier: "P2_10_49",
        distinct: 14,
        solo: 14,
        corpus_cards: 14,
        owner: "lowering/instructions.rs",
        blocker: "requires kinship shared-type reveal + conditional followup Operation",
    },
    MiscTailGap {
        opcode: "extort",
        tier: "P2_10_49",
        distinct: 14,
        solo: 9,
        corpus_cards: 18,
        owner: "lowering/instructions.rs",
        blocker: "requires {W/B} optional hybrid payment + multiplayer drain Operation (CR 702.101)",
    },
    MiscTailGap {
        opcode: "choose_untap_lands",
        tier: "P2_10_49",
        distinct: 13,
        solo: 9,
        corpus_cards: 13,
        owner: "lowering/instructions.rs",
        blocker: "requires interactive land-selection untap Operation",
    },
    MiscTailGap {
        opcode: "inspect_target_library",
        tier: "P2_10_49",
        distinct: 12,
        solo: 12,
        corpus_cards: 12,
        owner: "lowering/instructions.rs",
        blocker: "requires private target-library inspection Operation",
    },
    MiscTailGap {
        opcode: "reveal_colored_hand_then_effect",
        tier: "P2_10_49",
        distinct: 12,
        solo: 11,
        corpus_cards: 12,
        owner: "lowering/instructions.rs",
        blocker: "requires selected_hand_reveal_count dynamic binding for Scent-cycle spells",
    },
    MiscTailGap {
        opcode: "gain_control_set",
        tier: "P2_10_49",
        distinct: 11,
        solo: 7,
        corpus_cards: 25,
        owner: "lowering/instructions.rs",
        blocker: "requires predicate-based multi-object control-change Operation",
    },
    MiscTailGap {
        opcode: "give_control",
        tier: "P2_10_49",
        distinct: 11,
        solo: 6,
        corpus_cards: 27,
        owner: "lowering/instructions.rs",
        blocker: "requires recipient parameter on Operation::GainControl (currently controller-only)",
    },
    MiscTailGap {
        opcode: "exchange_permanent_control",
        tier: "P2_10_49",
        distinct: 10,
        solo: 7,
        corpus_cards: 14,
        owner: "lowering/instructions.rs",
        blocker: "requires atomic two-permanent control-exchange Operation (CR 701.10)",
    },
    MiscTailGap {
        opcode: "endure",
        tier: "P3_2_9",
        distinct: 9,
        solo: 9,
        corpus_cards: 9,
        owner: "lowering/instructions.rs",
        blocker: "requires endure choice (N +1/+1 counters vs N/N Spirit token)",
    },
    MiscTailGap {
        opcode: "reveal_each_library_top",
        tier: "P3_2_9",
        distinct: 9,
        solo: 9,
        corpus_cards: 9,
        owner: "lowering/instructions.rs",
        blocker: "requires per-player top-card reveal + followup Operation",
    },
    MiscTailGap {
        opcode: "encode_cipher",
        tier: "P3_2_9",
        distinct: 9,
        solo: 0,
        corpus_cards: 14,
        owner: "lowering/instructions.rs",
        blocker: "requires cipher exile-encoding + combat-damage free-cast trigger (CR 702.99)",
    },
    MiscTailGap {
        opcode: "prohibit_casting_until_end_of_turn",
        tier: "P3_2_9",
        distinct: 8,
        solo: 6,
        corpus_cards: 11,
        owner: "lowering/instructions.rs",
        blocker: "requires temporary player-scoped cast-prohibition Operation",
    },
    MiscTailGap {
        opcode: "put_hand_cards_on_library_top",
        tier: "P3_2_9",
        distinct: 8,
        solo: 6,
        corpus_cards: 8,
        owner: "lowering/instructions.rs",
        blocker: "requires private hand-to-library-top ordering Operation",
    },
    MiscTailGap {
        opcode: "suspect_permanent",
        tier: "P3_2_9",
        distinct: 8,
        solo: 4,
        corpus_cards: 11,
        owner: "lowering/instructions.rs",
        blocker: "requires suspected designation state flag (menace + can't block, CR 701.60)",
    },
    MiscTailGap {
        opcode: "choose_permanents_to_keep_by_type",
        tier: "P3_2_9",
        distinct: 7,
        solo: 6,
        corpus_cards: 7,
        owner: "lowering/instructions.rs",
        blocker: "requires per-type keep-one sacrifice sweep Operation",
    },
    MiscTailGap {
        opcode: "add_types_until_end_of_turn",
        tier: "P3_2_9",
        distinct: 7,
        solo: 4,
        corpus_cards: 7,
        owner: "lowering/instructions.rs",
        blocker: "requires temporary card-type addition Modifier variant",
    },
    MiscTailGap {
        opcode: "win_game",
        tier: "P3_2_9",
        distinct: 7,
        solo: 3,
        corpus_cards: 22,
        owner: "lowering/instructions.rs",
        blocker: "requires Operation::WinGame { recipient: RecipientRef } + SBE/loss-check guard",
    },
    MiscTailGap {
        opcode: "retarget_stack_item",
        tier: "P3_2_9",
        distinct: 6,
        solo: 5,
        corpus_cards: 23,
        owner: "lowering/instructions.rs",
        blocker: "requires stack-item target-reassignment Operation (CR 115.7)",
    },
    MiscTailGap {
        opcode: "grant_next_spell_cost_reduction",
        tier: "P3_2_9",
        distinct: 6,
        solo: 4,
        corpus_cards: 6,
        owner: "lowering/instructions.rs",
        blocker: "requires one-shot delayed CastCostModifier Operation",
    },
    MiscTailGap {
        opcode: "create_damage_redirection",
        tier: "P3_2_9",
        distinct: 5,
        solo: 5,
        corpus_cards: 15,
        owner: "lowering/damage_rules.rs",
        blocker: "requires damage-redirection replacement shield Operation",
    },
    MiscTailGap {
        opcode: "cumulative_upkeep_life",
        tier: "P3_2_9",
        distinct: 5,
        solo: 3,
        corpus_cards: 5,
        owner: "lowering/instructions.rs",
        blocker: "requires non-mana life payment variant on Operation::CumulativeUpkeep",
    },
    MiscTailGap {
        opcode: "time_travel",
        tier: "P3_2_9",
        distinct: 5,
        solo: 3,
        corpus_cards: 8,
        owner: "lowering/instructions.rs",
        blocker: "requires time-counter increment/decrement choice over suspended/permanent objects (CR 701.55)",
    },
    MiscTailGap {
        opcode: "all_player_turn_rule",
        tier: "P3_2_9",
        distinct: 4,
        solo: 4,
        corpus_cards: 7,
        owner: "lowering/instructions.rs",
        blocker: "requires temporary turn-scoped player rule grant (hexproof/indestructible)",
    },
    MiscTailGap {
        opcode: "ascend",
        tier: "P3_2_9",
        distinct: 4,
        solo: 4,
        corpus_cards: 5,
        owner: "lowering/instructions.rs",
        blocker: "requires city's blessing designation flag + 10-permanent check (CR 702.131)",
    },
    MiscTailGap {
        opcode: "grant_cast_cascade",
        tier: "P3_2_9",
        distinct: 4,
        solo: 4,
        corpus_cards: 4,
        owner: "lowering/continuous.rs",
        blocker: "requires turn-scoped cast-cascade grant Operation",
    },
    MiscTailGap {
        opcode: "recruit",
        tier: "P3_2_9",
        distinct: 4,
        solo: 3,
        corpus_cards: 5,
        owner: "lowering/instructions.rs",
        blocker: "requires ring/recruit mechanic Operation",
    },
    MiscTailGap {
        opcode: "restore_owner_control",
        tier: "P3_2_9",
        distinct: 4,
        solo: 3,
        corpus_cards: 4,
        owner: "lowering/instructions.rs",
        blocker: "requires scoped control-restoration-to-owner Operation",
    },
    MiscTailGap {
        opcode: "exchange_life_and_source_characteristic",
        tier: "P3_2_9",
        distinct: 3,
        solo: 3,
        corpus_cards: 3,
        owner: "lowering/instructions.rs",
        blocker: "requires atomic life-total/toughness exchange Operation (CR 701.10)",
    },
    MiscTailGap {
        opcode: "exchange_two_life_totals",
        tier: "P3_2_9",
        distinct: 3,
        solo: 3,
        corpus_cards: 5,
        owner: "lowering/instructions.rs",
        blocker: "requires atomic two-player life-total exchange Operation",
    },
    MiscTailGap {
        opcode: "control_next_turn",
        tier: "P3_2_9",
        distinct: 3,
        solo: 1,
        corpus_cards: 3,
        owner: "lowering/instructions.rs",
        blocker: "requires turn-controller override + compensation turn Operation (CR 722)",
    },
    MiscTailGap {
        opcode: "lose_game",
        tier: "P3_2_9",
        distinct: 3,
        solo: 1,
        corpus_cards: 12,
        owner: "lowering/instructions.rs",
        blocker: "requires Operation::LoseGame { recipient: RecipientRef } + replacement guard",
    },
    MiscTailGap {
        opcode: "end_turn",
        tier: "P3_2_9",
        distinct: 2,
        solo: 2,
        corpus_cards: 4,
        owner: "lowering/instructions.rs",
        blocker: "requires CR 723 end-the-turn stack-exile + cleanup jump Operation",
    },
    MiscTailGap {
        opcode: "choose_card_name",
        tier: "P3_2_9",
        distinct: 2,
        solo: 1,
        corpus_cards: 2,
        owner: "lowering/instructions.rs",
        blocker: "requires chosen-card-name designation state (CR 201.4)",
    },
    MiscTailGap {
        opcode: "resolve_fixed_object_action",
        tier: "P3_2_9",
        distinct: 2,
        solo: 0,
        corpus_cards: 3,
        owner: "lowering/instructions.rs",
        blocker: "requires become_blocked / generic fixed-object action Operation",
    },
];

/// Returns `true` if a misc-tail opcode already has a dedicated lowerer in
/// another module and should not be re-implemented here.
pub fn is_already_lowered_elsewhere(op: &str) -> bool {
    matches!(
        op,
        "tempt_with_the_ring"
            | "schedule_turn_skip"
            | "grant_cast_permission"
            | "search_named_library_or_graveyard"
            | "reveal_library_top_for"
            | "choose_option"
            | "create_damage_prevention_shield"
            | "gain_control"
    )
}

fn err(msg: impl Into<String>) -> LoweringError {
    LoweringError::native(msg)
}

fn str_field<'a>(map: &'a Map<String, Value>, key: &str) -> Option<&'a str> {
    map.get(key).and_then(Value::as_str)
}

fn require_exact_keys(map: &Map<String, Value>, expected: &[&str], op: &str) -> LoweringResult<()> {
    if map.len() != expected.len() || !expected.iter().all(|k| map.contains_key(*k)) {
        return Err(err(format!(
            "{op} has unexpected instruction fields; expected {expected:?}"
        )));
    }
    Ok(())
}

/// Lower `become_monarch` (51 corpus cards: 50 `$controller`, 1 `$target.0`)
/// into [`Operation::AcquireMonarch`].
///
/// Closed schema (v6+):
/// - Exact keys: `["op", "player"]`
/// - `player`: `"$controller"` (no target requirement) or `"$target.0"`
///   (requires `targets == [TargetRequirement::Player]`).
pub fn lower_become_monarch(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 6 {
        return Err(err("become_monarch requires schema version 6+"));
    }
    if str_field(map, "op") != Some("become_monarch") {
        return Err(err("expected opcode `become_monarch`"));
    }
    require_exact_keys(map, &["op", "player"], "become_monarch")?;

    let recipient = match str_field(map, "player") {
        Some("$controller") => RecipientRef::Controller,
        Some("$target.0") => {
            if targets != [TargetRequirement::Player] {
                return Err(err(
                    "become_monarch with `player: \"$target.0\"` requires sole Player target",
                ));
            }
            RecipientRef::AnnouncedTarget { slot: 0 }
        }
        Some(other) => {
            return Err(err(format!(
                "become_monarch has unsupported player `{other}`"
            )));
        }
        None => return Err(err("become_monarch `player` must be a string")),
    };

    Ok(Operation::AcquireMonarch { recipient })
}

/// Lower closed 3-key `extra_turn` instructions (33/39 corpus cards) into
/// [`Operation::ExtraTurn`].
///
/// Extends `instructions::lower_extra_turn` by also accepting
/// `player: "$controller"` (27 corpus cards) alongside `player: "$target.0"`
/// (6 corpus cards). Extended variants (`extra_turn_end_step_loss_version`,
/// `spell_color_history_version`, `$target_group.*`) fail closed.
pub fn lower_extra_turn_tail(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 5 {
        return Err(err("extra_turn requires schema version 5+"));
    }
    if str_field(map, "op") != Some("extra_turn") {
        return Err(err("expected opcode `extra_turn`"));
    }
    if map.contains_key("extra_turn_end_step_loss_version") {
        return Err(err(
            "extra_turn with `extra_turn_end_step_loss_version` awaits delayed end-step loss hook",
        ));
    }
    if map.contains_key("spell_color_history_version") {
        return Err(err(
            "extra_turn with `spell_color_history_version` awaits cast-color history condition",
        ));
    }
    require_exact_keys(map, &["op", "player", "source"], "extra_turn")?;
    if str_field(map, "source") != Some("$source") {
        return Err(err("extra_turn requires `source: \"$source\"`"));
    }

    let recipient = match str_field(map, "player") {
        Some("$controller") => {
            if !targets.is_empty() {
                return Err(err(
                    "extra_turn for `$controller` does not accept announced targets",
                ));
            }
            RecipientRef::Controller
        }
        Some("$target.0") => {
            if targets != [TargetRequirement::Player] {
                return Err(err(
                    "extra_turn for `$target.0` requires sole announced Player target",
                ));
            }
            RecipientRef::AnnouncedTarget { slot: 0 }
        }
        Some(other) => {
            return Err(err(format!("extra_turn has unsupported player `{other}`")));
        }
        None => return Err(err("extra_turn `player` must be a string")),
    };

    Ok(Operation::ExtraTurn { recipient })
}

/// Fail closed with an explicit ranked-gap diagnostic for any unrepresented
/// misc-tail opcode.
pub fn lower_misc_tail_fail_closed(
    _ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    _targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    let op = str_field(map, "op").unwrap_or("<missing>");
    if is_already_lowered_elsewhere(op) {
        return Err(err(format!(
            "opcode `{op}` is already owned by an existing lowering module; dispatch there"
        )));
    }
    if let Some(gap) = MISC_TAIL_GAP_REPORT.iter().find(|g| g.opcode == op) {
        return Err(err(format!(
            "unsupported misc-tail opcode `{op}` ({}, distinct={}, corpus={}): {}",
            gap.tier, gap.distinct, gap.corpus_cards, gap.blocker
        )));
    }
    Err(err(format!("unsupported misc-tail opcode `{op}`")))
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::game::lowering::input::{AbilityIR, CardProgram, CardRecord, FaceIR};
    use serde_json::json;

    fn make_ctx_data(effects: Vec<Value>) -> (CardRecord, CardProgram) {
        let ability = AbilityIR {
            key: "card-1:resolve:front:n1".to_string(),
            ability_id: "card-1:resolve:front:n1".to_string(),
            face_id: Some("front".to_string()),
            event: "resolve".to_string(),
            active_zone: "stack".to_string(),
            destination: Some("graveyard".to_string()),
            trust_level: "trusted".to_string(),
            coverage: vec!["generated_oracle_ir".to_string()],
            effects,
            provenance: json!({ "face_id": "front" }),
            ..Default::default()
        };
        let record = CardRecord {
            oracle_id: "card-1".to_string(),
            name: "Test Card".to_string(),
            layout: "normal".to_string(),
            type_line: "Sorcery".to_string(),
            mana_cost: Some("{3}{U}".to_string()),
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

    fn as_map(val: &Value) -> &Map<String, Value> {
        val.as_object().expect("test payload must be object")
    }

    #[test]
    fn become_monarch_lowers_controller_and_target_and_fails_closed() {
        let payload = json!({ "op": "become_monarch", "player": "$controller" });
        let (rec, prog) = make_ctx_data(vec![payload.clone()]);
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base.for_ability(&prog.abilities[0]).unwrap().for_instruction(0);
        let mut derivs = Vec::new();

        assert_eq!(
            lower_become_monarch(&ctx, as_map(&payload), &[], &mut derivs).unwrap(),
            Operation::AcquireMonarch {
                recipient: RecipientRef::Controller
            }
        );

        let target_payload = json!({ "op": "become_monarch", "player": "$target.0" });
        assert_eq!(
            lower_become_monarch(
                &ctx,
                as_map(&target_payload),
                &[TargetRequirement::Player],
                &mut derivs
            )
            .unwrap(),
            Operation::AcquireMonarch {
                recipient: RecipientRef::AnnouncedTarget { slot: 0 }
            }
        );

        // Missing player target must fail.
        assert!(lower_become_monarch(&ctx, as_map(&target_payload), &[], &mut derivs).is_err());

        // Unknown field must fail.
        let extra = json!({ "op": "become_monarch", "player": "$controller", "extra": 1 });
        assert!(lower_become_monarch(&ctx, as_map(&extra), &[], &mut derivs).is_err());

        // Bad player ref must fail.
        let bad_player = json!({ "op": "become_monarch", "player": "$opponent" });
        assert!(lower_become_monarch(&ctx, as_map(&bad_player), &[], &mut derivs).is_err());

        // Schema < 6 must fail.
        let base_v5 = LoweringContext::new(&rec, &prog, 5);
        let ctx_v5 = base_v5.for_ability(&prog.abilities[0]).unwrap().for_instruction(0);
        assert!(lower_become_monarch(&ctx_v5, as_map(&payload), &[], &mut derivs).is_err());
    }

    #[test]
    fn extra_turn_tail_lowers_controller_and_target_and_rejects_extensions() {
        let controller = json!({
            "op": "extra_turn",
            "player": "$controller",
            "source": "$source"
        });
        let (rec, prog) = make_ctx_data(vec![controller.clone()]);
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base.for_ability(&prog.abilities[0]).unwrap().for_instruction(0);
        let mut derivs = Vec::new();

        assert_eq!(
            lower_extra_turn_tail(&ctx, as_map(&controller), &[], &mut derivs).unwrap(),
            Operation::ExtraTurn {
                recipient: RecipientRef::Controller
            }
        );

        let targeted = json!({
            "op": "extra_turn",
            "player": "$target.0",
            "source": "$source"
        });
        assert_eq!(
            lower_extra_turn_tail(
                &ctx,
                as_map(&targeted),
                &[TargetRequirement::Player],
                &mut derivs
            )
            .unwrap(),
            Operation::ExtraTurn {
                recipient: RecipientRef::AnnouncedTarget { slot: 0 }
            }
        );

        // Controller extra turn with stray target fails.
        assert!(lower_extra_turn_tail(
            &ctx,
            as_map(&controller),
            &[TargetRequirement::Player],
            &mut derivs
        )
        .is_err());

        // Extended variants fail closed with explicit diagnostics.
        let end_step_loss = json!({
            "op": "extra_turn",
            "player": "$controller",
            "source": "$source",
            "extra_turn_end_step_loss_version": 1
        });
        assert!(lower_extra_turn_tail(&ctx, as_map(&end_step_loss), &[], &mut derivs)
            .unwrap_err()
            .to_string()
            .contains("extra_turn_end_step_loss_version"));

        let color_history = json!({
            "op": "extra_turn",
            "player": "$controller",
            "source": "$source",
            "spell_color_history_version": 1,
            "opponent_cast_color": "U"
        });
        assert!(lower_extra_turn_tail(&ctx, as_map(&color_history), &[], &mut derivs)
            .unwrap_err()
            .to_string()
            .contains("spell_color_history_version"));

        // Schema < 5 fails.
        let base_v4 = LoweringContext::new(&rec, &prog, 4);
        let ctx_v4 = base_v4.for_ability(&prog.abilities[0]).unwrap().for_instruction(0);
        assert!(lower_extra_turn_tail(&ctx_v4, as_map(&controller), &[], &mut derivs).is_err());
    }

    #[test]
    fn gap_report_is_ranked_and_fail_closed_surfaces_blocker() {
        assert!(!MISC_TAIL_GAP_REPORT.is_empty());
        for pair in MISC_TAIL_GAP_REPORT.windows(2) {
            assert!(
                pair[0].distinct >= pair[1].distinct,
                "gap report out of order: {} ({}) before {} ({})",
                pair[0].opcode,
                pair[0].distinct,
                pair[1].opcode,
                pair[1].distinct
            );
        }

        let (rec, prog) = make_ctx_data(vec![]);
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base.for_ability(&prog.abilities[0]).unwrap().for_instruction(0);
        let mut derivs = Vec::new();

        for op in [
            "choose_creature_type",
            "create_compiled_emblem",
            "choose_damage_source",
            "manifest_card",
            "discover",
            "win_game",
            "lose_game",
            "time_travel",
            "ascend",
            "choose_card_name",
            "end_turn",
        ] {
            let payload = json!({ "op": op });
            let err_msg = lower_misc_tail_fail_closed(&ctx, as_map(&payload), &[], &mut derivs)
                .unwrap_err()
                .to_string();
            assert!(
                err_msg.contains(op),
                "expected error for `{op}` to name opcode, got: {err_msg}"
            );
        }

        assert!(is_already_lowered_elsewhere("tempt_with_the_ring"));
        assert!(is_already_lowered_elsewhere("search_named_library_or_graveyard"));
        assert!(!is_already_lowered_elsewhere("choose_creature_type"));
    }
}
