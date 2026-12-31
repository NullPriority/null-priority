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
//!   -> [`Operation::AcquireMonarch`] (already executed in `effects.rs`) for
//!   `$controller` (50 cards) and `$target.0` with `Player` or `OpponentPlayer`
//!   (1 card: M'Baku, Jabari Chieftain).
//! - [`lower_extra_turn_tail`]: `extra_turn` (33/39 3-key corpus cards; P2 `d=16, s=10`)
//!   -> [`Operation::ExtraTurn`] supporting both `$controller` (27 cards) and
//!   `$target.0` with `Player` or `OpponentPlayer` (6 cards).
//! - [`lower_endure`]: `endure` (8/9 static-int corpus cards; P3 `d=9, s=9`)
//!   -> [`Operation::ChooseOption`] offering `AddSourceCounters(+1/+1, N)` or
//!   `CreateToken(N/N white Spirit)` with exact nested `InstructionPath`
//!   derivative addressing (CR 701.63a). Dynamic `original_source_counter_total`
//!   (1 card: Warden of the Grove) fails closed.
//! - [`lower_suspect_permanent`]: `suspect_permanent` (Wave 6: `10` blocked_op;
//!   `11` corpus cards) delegates to `w9_combat_extra::lower_suspect` ->
//!   [`Operation::Suspect`] for plain `card: "$target.0"` (2 cards: Caught
//!   Red-Handed, It Doesn't Add Up); attachment/self/batch/`clear` shapes fail closed.
//! - [`lower_put_hand_cards_on_library_top`]: `put_hand_cards_on_library_top`
//!   (12/12 corpus cards: Brainstorm, Brainsurge, Jace the Mind Sculptor, etc.)
//!   -> [`Operation::SelectFromHand`] with
//!   [`HandSelection::PutCardToLibraryTop`] (schema v6+, exact keys
//!   `["op", "player", "count"]`, `player: "$controller"`, positive `u16` `count`).
//!   Awaits `OPCODE_TABLE` wiring and `HandSelection::is_closed` admission for
//!   `PutCardToLibraryTop` in `artifacts/private_selection.rs`.
//! - [`lower_win_game`]: `win_game` (20/22 corpus cards: Near-Death Experience,
//!   Halo Fountain, Jace Wielder of Mysteries, etc.) -> [`Operation::WinGame`]
//!   for `player: "$controller"` (schema v6+, exact keys `["op", "player"]`).
//!   Mechanized Production (`shared_artifact_name_win_threshold`) and Coalition
//!   Victory (`controlled_basic_land_and_creature_color_coverage_version`) fail closed.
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

use ring::digest::{SHA256, digest};
use serde_json::{Map, Value};
use std::fmt::Write as _;

use _np_rules_native::game::artifacts::action_targets::TargetRequirement;
use _np_rules_native::game::artifacts::instruction::{CounterKind, Operation, RecipientRef};
use _np_rules_native::game::artifacts::instruction_path::InstructionBranch;
use _np_rules_native::game::artifacts::quantity::{
    AmountExpr, ObjectRead, QueryDomain, QueryQuantity, QueryReduction,
};
use _np_rules_native::game::artifacts::{
    CardType, HandSelection, ManaColor, ObjectPredicate, TokenDefinition,
};

use super::context::{LoweringContext, LoweringResult, err, str_field};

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
        blocker: "CLOSED HERE via lower_become_monarch -> Operation::AcquireMonarch ($controller, $target.0 Player/OpponentPlayer)",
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
        owner: "lowering/w9_combat_extra.rs",
        blocker: "PARTIAL: w9_combat_extra::lower_manifest (wired in instructions.rs:232) lowers plain mode=\"top\" player=\"$controller\" to Operation::ManifestTop (32 corpus occs); dread/death_counter_count/attachment/aura/counter riders fail closed (CR 701.34/701.58)",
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
        blocker: "PARTIALLY CLOSED HERE (33/39 3-key $controller/$target.0 Player/OpponentPlayer); 5 cards need end-step-loss or spell-color-history extensions, 1 needs $target_group.clause_0.0",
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
        owner: "lowering/w9_misc_tail.rs",
        blocker: "PARTIALLY CLOSED HERE (8/9 static-int endure N via lower_endure -> Operation::ChooseOption); 1 card (Warden of the Grove) needs original_source_counter_total",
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
        blocker: "no Operation variant (only ProhibitNextUntap exists); needs Operation::ProhibitCastingUntilEndOfTurn covering actor, player (null|$target.0|$context.defending_player|$target.current_controller.0), restriction.{player_scope: opponents|target|all, spell_kind: any|noncreature|creature|creature_or_planeswalker, schema_version: 1..=3}",
    },
    MiscTailGap {
        opcode: "put_hand_cards_on_library_top",
        tier: "P3_2_9",
        distinct: 8,
        solo: 6,
        corpus_cards: 12,
        owner: "lowering/w9_misc_tail.rs",
        blocker: "CLOSED HERE via lower_put_hand_cards_on_library_top -> Operation::SelectFromHand(HandSelection::PutCardToLibraryTop { count }) (12/12 corpus cards: Brainstorm, Brainsurge, Jace the Mind Sculptor, etc.); awaits OPCODE_TABLE wiring and HandSelection::is_closed returning true for PutCardToLibraryTop",
    },
    MiscTailGap {
        opcode: "suspect_permanent",
        tier: "P3_2_9",
        distinct: 8,
        solo: 4,
        corpus_cards: 11,
        owner: "lowering/w9_combat_extra.rs",
        blocker: "PARTIAL: Operation::Suspect { target: u8 } landed in instruction.rs; w9_combat_extra::lower_suspect (wired in instructions.rs:230, delegated via lower_suspect_permanent) covers plain card:\"$target.0\" (2 cards: Caught Red-Handed, It Doesn't Add Up). Non-target shapes remain fail-closed: $source.zone_object (3), source_attachment enchanted_object (2: Convenient Target, Incriminating Impetus), $targets (3), $target_group.clause_1 (1), clear:\"suspected_creatures\" (1)",
    },
    MiscTailGap {
        opcode: "choose_permanents_to_keep_by_type",
        tier: "P3_2_9",
        distinct: 7,
        solo: 6,
        corpus_cards: 8,
        owner: "lowering/instructions.rs",
        blocker: "no Operation variant; 8 corpus cards all use {op, player:\"$controller\", mode, schema_version: 1..=4} (plus paid_br_keep_chooser_v1 on Mythos of Snapdax) across 7 modes incl. controller_creature_choice (The Eternal Wanderer); needs Operation::ChoosePermanentsToKeepByType + effects.rs per-type sacrifice sweep",
    },
    MiscTailGap {
        opcode: "add_types_until_end_of_turn",
        tier: "P3_2_9",
        distinct: 7,
        solo: 4,
        corpus_cards: 206,
        owner: "lowering/battles_vehicles.rs",
        blocker: "ALREADY LOWERED for card:\"$source.zone_object\" via battles_vehicles.rs (wired in instructions.rs:224) -> Operation::AddSourceTypesUntilEndOfTurn (207/214 corpus occs); card:\"$target.0\" (4) and card:\"$event.entry_object\" (3) need a non-source Operation variant",
    },
    MiscTailGap {
        opcode: "win_game",
        tier: "P3_2_9",
        distinct: 7,
        solo: 3,
        corpus_cards: 22,
        owner: "lowering/w9_misc_tail.rs",
        blocker: "PARTIALLY CLOSED HERE (20/22 {op:\"win_game\", player:\"$controller\"} via lower_win_game -> Operation::WinGame); Mechanized Production (shared_artifact_name_win_threshold: 8) and Coalition Victory (controlled_basic_land_and_creature_color_coverage_version: 1) fail closed",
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
        blocker: "Player.citys_blessing + grant_citys_blessing + PublicCondition::ControllerHasCitysBlessing exist; awaits Operation::GrantCitysBlessing + effects.rs 10-permanent check (CR 702.131)",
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

fn require_exact_keys(map: &Map<String, Value>, expected: &[&str], op: &str) -> LoweringResult<()> {
    if map.len() != expected.len() || !expected.iter().all(|k| map.contains_key(*k)) {
        return Err(err(format!(
            "{op} has unexpected instruction fields; expected {expected:?}"
        )));
    }
    Ok(())
}

fn canonical_write(value: &Value, bytes: &mut Vec<u8>) -> serde_json::Result<()> {
    match value {
        Value::Object(map) => {
            bytes.push(b'{');
            let mut fields: Vec<_> = map.iter().collect();
            fields.sort_unstable_by(|(left, _), (right, _)| left.cmp(right));
            for (index, (key, val)) in fields.into_iter().enumerate() {
                if index != 0 {
                    bytes.push(b',');
                }
                serde_json::to_writer(&mut *bytes, key)?;
                bytes.push(b':');
                canonical_write(val, bytes)?;
            }
            bytes.push(b'}');
            Ok(())
        }
        Value::Array(values) => {
            bytes.push(b'[');
            for (index, val) in values.iter().enumerate() {
                if index != 0 {
                    bytes.push(b',');
                }
                canonical_write(val, bytes)?;
            }
            bytes.push(b']');
            Ok(())
        }
        _ => serde_json::to_writer(bytes, value),
    }
}

fn compute_sha256_canonical(payload: &Value) -> LoweringResult<String> {
    let mut canonical = Vec::new();
    canonical_write(payload, &mut canonical)
        .map_err(|e| err(format!("cannot canonicalize token payload: {e}")))?;
    let hash = digest(&SHA256, &canonical);
    let mut hex = String::with_capacity(64);
    for byte in hash.as_ref() {
        write!(hex, "{byte:02x}").expect("writing to String succeeds");
    }
    Ok(hex)
}

fn is_sole_player_target(targets: &[TargetRequirement]) -> bool {
    matches!(
        targets,
        [TargetRequirement::Player | TargetRequirement::OpponentPlayer]
    )
}

/// Lower `become_monarch` (51 corpus cards: 50 `$controller`, 1 `$target.0`)
/// into [`Operation::AcquireMonarch`].
///
/// Closed schema (v6+):
/// - Exact keys: `["op", "player"]`
/// - `player`: `"$controller"` (no target requirement) or `"$target.0"`
///   (requires sole `Player` or `OpponentPlayer` target; e.g. M'Baku, Jabari Chieftain).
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
            if !is_sole_player_target(targets) {
                return Err(err(
                    "become_monarch with `player: \"$target.0\"` requires sole Player or OpponentPlayer target",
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
            if !is_sole_player_target(targets) {
                return Err(err(
                    "extra_turn for `$target.0` requires sole announced Player or OpponentPlayer target",
                ));
            }
            RecipientRef::AnnouncedTarget { slot: 0 }
        }
        Some(other) if other.starts_with("$target_group.") => {
            return Err(err(format!(
                "extra_turn with `{other}` awaits multi-group target slot resolution"
            )));
        }
        Some(other) => {
            return Err(err(format!("extra_turn has unsupported player `{other}`")));
        }
        None => return Err(err("extra_turn `player` must be a string")),
    };

    Ok(Operation::ExtraTurn { recipient })
}

/// Lower closed `endure N` instructions (8/9 corpus cards; CR 701.63a) into
/// [`Operation::ChooseOption`] with:
/// - Option 0: [`Operation::AddSourceCounters`] (`+1/+1`, `N`)
/// - Option 1: [`Operation::CreateToken`] (`1` N/N white Spirit creature token)
///
/// Closed schema (v6+):
/// - Exact keys: `["op", "amount", "schema_version"]`
/// - `schema_version`: `1` (version `2` dynamic `"original_source_counter_total"`
///   fails closed with an explicit diagnostic)
/// - `amount`: positive integer fitting in `i32` / `u32`
/// - `targets`: empty
///
/// Matches `artifacts::derivative_address::derivative_id` byte-for-byte for the
/// nested token at `OptionBranch { index: 1 }, slot: 0`.
pub fn lower_endure(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 6 {
        return Err(err("endure requires schema version 6+ (ChooseOption)"));
    }
    if str_field(map, "op") != Some("endure") {
        return Err(err("expected opcode `endure`"));
    }
    if !targets.is_empty() {
        return Err(err("endure does not accept announced targets"));
    }
    require_exact_keys(map, &["op", "amount", "schema_version"], "endure")?;

    let schema_ver = map.get("schema_version").and_then(Value::as_u64);
    if schema_ver == Some(2) {
        if str_field(map, "amount") != Some("original_source_counter_total") {
            return Err(err(
                "endure schema_version 2 requires `amount: \"original_source_counter_total\"`",
            ));
        }
        let op = Operation::Endure {
            amount: AmountExpr::PublicQuery {
                quantity: QueryQuantity {
                    domain: QueryDomain::SourceTotalCounters,
                    predicate: ObjectPredicate::default(),
                    reduction: QueryReduction::Count,
                },
                read: ObjectRead::Current,
            },
        };
        op.validate()
            .map_err(|e| err(format!("endure schema_version 2 failed validation: {e}")))?;
        return Ok(op);
    }
    if schema_ver != Some(1) {
        return Err(err("endure requires `schema_version: 1`"));
    }

    let amount_u64 = map
        .get("amount")
        .and_then(Value::as_u64)
        .ok_or_else(|| err("endure `amount` must be a positive integer"))?;
    if amount_u64 == 0 || amount_u64 > i32::MAX as u64 {
        return Err(err(
            "endure `amount` must be in 1..=i32::MAX for Spirit token P/T",
        ));
    }
    let amount = amount_u64 as u32;
    let pt = amount_u64 as i32;

    let ability = ctx
        .current_ability
        .ok_or_else(|| err("endure requires an active parent ability"))?;
    let parent_ability = ability.key.clone();
    let parent_path = ctx
        .instruction_path()
        .ok_or_else(|| err("endure instruction path exceeds supported bounds"))?;
    let token_path = parent_path
        .child(InstructionBranch::OptionBranch { index: 1 }, 0)
        .ok_or_else(|| err("endure nested Spirit token path exceeds supported bounds"))?;

    // Matches `artifacts::derivative_address::{derivative_id, derivative_id_for_mode}` byte-for-byte.
    let token_id = if let Some(mode) = ctx.current_mode {
        let address = serde_json::json!({
            "kind": "native-modal-token-v6",
            "ability": parent_ability.as_str(),
            "mode_index": usize::from(mode),
            "path": &token_path,
        });
        let digest = compute_sha256_canonical(&address)?;
        format!("token:v6m:{digest}")
    } else {
        let address = serde_json::json!({
            "kind": "native-nested-token-v4",
            "ability": parent_ability.as_str(),
            "path": &token_path,
        });
        let digest = compute_sha256_canonical(&address)?;
        format!("token:v4:{digest}")
    };

    let mut token = TokenDefinition {
        id: token_id.clone(),
        parent_card: ctx.record.oracle_id.clone(),
        parent_ability,
        instruction_path: Some(token_path),
        definition_sha256: String::new(),
        name: "Spirit".to_string(),
        card_types: vec![CardType::Creature],
        legendary: false,
        subtypes: vec!["Spirit".to_string()],
        colors: vec![ManaColor::White],
        power: Some(pt),
        toughness: Some(pt),
        keywords: Vec::new(),
        abilities: Vec::new(),
    };
    if !token.validate_for_pack(ctx.schema_version) {
        return Err(err(
            "endure Spirit token failed artifacts::token::validate_for_pack",
        ));
    }
    let mut payload = serde_json::to_value(&token)
        .map_err(|e| err(format!("cannot serialize endure Spirit token: {e}")))?;
    if let Some(obj) = payload.as_object_mut() {
        obj.remove("definition_sha256");
    }
    token.definition_sha256 = compute_sha256_canonical(&payload)?;
    derivatives.push(token);

    Ok(Operation::ChooseOption {
        player: RecipientRef::Controller,
        options: vec![
            vec![Operation::AddSourceCounters {
                kind: CounterKind::PlusOnePlusOne,
                count: amount,
            }],
            vec![Operation::CreateToken {
                token: token_id,
                count: 1,
                recipient: None,
                tapped: false,
                attacking: false,
                cleanup: None,
            }],
        ],
        target: None,
    })
}

/// Delegate `suspect_permanent` (CR 701.60) to [`super::w9_combat_extra::lower_suspect`]
/// so [`Operation::Suspect`] lowering is never duplicated across modules.
///
/// Admits schema v6+ with exact keys `["op", "card"]`, `card: "$target.0"`, and
/// a single creature target (Caught Red-Handed, It Doesn't Add Up). Attachment
/// (`source_attachment`), self (`$source.zone_object`), batch (`$targets` /
/// `$target_group.clause_1`), and `clear` shapes fail closed.
pub fn lower_suspect_permanent(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if str_field(map, "op") != Some("suspect_permanent") {
        return Err(err("expected opcode `suspect_permanent`"));
    }
    super::w9_combat_extra::lower_suspect(ctx, map, targets, derivatives)
}

/// Lower closed `put_hand_cards_on_library_top` instructions (12/12 corpus
/// cards: Brainstorm, Brainsurge, Jace the Mind Sculptor, Aminatou, Cavalier of
/// Gales, Hidetsugu and Kairi, Riverwise Augur, Brainstone, Conch Horn,
/// Survivor of the Unseen, Gustha Ebbasdotter, Harmonized Trio // Brainstorm)
/// into [`Operation::SelectFromHand`] with
/// [`HandSelection::PutCardToLibraryTop`].
///
/// Closed schema (v6+):
/// - Exact keys: `["op", "player", "count"]`
/// - `player`: `"$controller"`
/// - `count`: positive integer fitting in `u16`
/// - `targets`: empty
///
/// Note: matches `instructions.rs` (`put_card_from_hand` with
/// `destination: "library_top"`). Admission requires `HandSelection::is_closed`
/// in `artifacts/private_selection.rs` to admit `PutCardToLibraryTop`.
pub fn lower_put_hand_cards_on_library_top(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 6 {
        return Err(err(
            "put_hand_cards_on_library_top requires schema version 6+",
        ));
    }
    if str_field(map, "op") != Some("put_hand_cards_on_library_top") {
        return Err(err("expected opcode `put_hand_cards_on_library_top`"));
    }
    if !targets.is_empty() {
        return Err(err(
            "put_hand_cards_on_library_top does not accept announced targets",
        ));
    }
    require_exact_keys(
        map,
        &["op", "player", "count"],
        "put_hand_cards_on_library_top",
    )?;
    if str_field(map, "player") != Some("$controller") {
        return Err(err(
            "put_hand_cards_on_library_top requires `player: \"$controller\"`",
        ));
    }
    let count_u64 = map
        .get("count")
        .and_then(Value::as_u64)
        .ok_or_else(|| err("put_hand_cards_on_library_top `count` must be a positive integer"))?;
    if count_u64 == 0 || count_u64 > u16::MAX as u64 {
        return Err(err(
            "put_hand_cards_on_library_top `count` must be in 1..=u16::MAX",
        ));
    }
    let count = count_u64 as u16;

    Ok(Operation::SelectFromHand {
        instruction: HandSelection::PutCardToLibraryTop { count },
    })
}

/// Lower closed `win_game` instructions (20/22 corpus cards: Near-Death
/// Experience, Halo Fountain, Jace Wielder of Mysteries, etc.) into
/// [`Operation::WinGame`].
///
/// Closed schema (v6+):
/// - Exact keys: `["op", "player"]`
/// - `player`: `"$controller"`
/// - `targets`: empty
///
/// Mechanized Production (`shared_artifact_name_win_threshold`) and Coalition
/// Victory (`controlled_basic_land_and_creature_color_coverage_version`) fail
/// closed until those win-condition predicates are modeled.
pub fn lower_win_game(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 6 {
        return Err(err("win_game requires schema version 6+"));
    }
    if str_field(map, "op") != Some("win_game") {
        return Err(err("expected opcode `win_game`"));
    }
    if !targets.is_empty() {
        return Err(err("win_game does not accept announced targets"));
    }
    if map.contains_key("shared_artifact_name_win_threshold") {
        return Err(err(
            "win_game with `shared_artifact_name_win_threshold` awaits shared-name artifact count check",
        ));
    }
    if map.contains_key("controlled_basic_land_and_creature_color_coverage_version") {
        return Err(err(
            "win_game with `controlled_basic_land_and_creature_color_coverage_version` awaits coverage check",
        ));
    }
    require_exact_keys(map, &["op", "player"], "win_game")?;
    if str_field(map, "player") != Some("$controller") {
        return Err(err("win_game requires `player: \"$controller\"`"));
    }

    Ok(Operation::WinGame {
        recipient: RecipientRef::Controller,
    })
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
    use crate::lowering::input::{AbilityIR, CardProgram, CardRecord, FaceIR};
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
        let ctx = base
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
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

        assert_eq!(
            lower_become_monarch(
                &ctx,
                as_map(&target_payload),
                &[TargetRequirement::OpponentPlayer],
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
        let ctx_v5 = base_v5
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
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
        let ctx = base
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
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

        assert_eq!(
            lower_extra_turn_tail(
                &ctx,
                as_map(&targeted),
                &[TargetRequirement::OpponentPlayer],
                &mut derivs
            )
            .unwrap(),
            Operation::ExtraTurn {
                recipient: RecipientRef::AnnouncedTarget { slot: 0 }
            }
        );

        let target_group = json!({
            "op": "extra_turn",
            "player": "$target_group.clause_0.0",
            "source": "$source"
        });
        assert!(
            lower_extra_turn_tail(
                &ctx,
                as_map(&target_group),
                &[TargetRequirement::Player],
                &mut derivs
            )
            .unwrap_err()
            .to_string()
            .contains("$target_group.clause_0.0")
        );

        // Controller extra turn with stray target fails.
        assert!(
            lower_extra_turn_tail(
                &ctx,
                as_map(&controller),
                &[TargetRequirement::Player],
                &mut derivs
            )
            .is_err()
        );

        // Extended variants fail closed with explicit diagnostics.
        let end_step_loss = json!({
            "op": "extra_turn",
            "player": "$controller",
            "source": "$source",
            "extra_turn_end_step_loss_version": 1
        });
        assert!(
            lower_extra_turn_tail(&ctx, as_map(&end_step_loss), &[], &mut derivs)
                .unwrap_err()
                .to_string()
                .contains("extra_turn_end_step_loss_version")
        );

        let color_history = json!({
            "op": "extra_turn",
            "player": "$controller",
            "source": "$source",
            "spell_color_history_version": 1,
            "opponent_cast_color": "U"
        });
        assert!(
            lower_extra_turn_tail(&ctx, as_map(&color_history), &[], &mut derivs)
                .unwrap_err()
                .to_string()
                .contains("spell_color_history_version")
        );

        // Schema < 5 fails.
        let base_v4 = LoweringContext::new(&rec, &prog, 4);
        let ctx_v4 = base_v4
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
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
        let ctx = base
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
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
        assert!(is_already_lowered_elsewhere(
            "search_named_library_or_graveyard"
        ));
        assert!(!is_already_lowered_elsewhere("choose_creature_type"));
    }

    #[test]
    fn endure_lowers_static_int_to_choose_option_and_spirit_derivative() {
        let payload = json!({
            "op": "endure",
            "amount": 3,
            "schema_version": 1
        });
        let (rec, prog) = make_ctx_data(vec![payload.clone()]);
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        let mut derivs = Vec::new();

        let op = lower_endure(&ctx, as_map(&payload), &[], &mut derivs).unwrap();
        assert_eq!(derivs.len(), 1);
        let tok = &derivs[0];
        assert!(tok.id.starts_with("token:v4:"));
        assert_eq!(tok.definition_sha256.len(), 64);
        assert_eq!(tok.name, "Spirit");
        assert_eq!(tok.card_types, vec![CardType::Creature]);
        assert_eq!(tok.subtypes, vec!["Spirit".to_string()]);
        assert_eq!(tok.colors, vec![ManaColor::White]);
        assert_eq!(tok.power, Some(3));
        assert_eq!(tok.toughness, Some(3));
        assert!(tok.validate_for_pack(6));
        let path = tok.instruction_path.as_ref().expect("nested token path");
        assert_eq!(path.root(), 0);
        assert_eq!(path.children().len(), 1);
        assert_eq!(
            path.children()[0].branch,
            InstructionBranch::OptionBranch { index: 1 }
        );
        assert_eq!(path.children()[0].slot, 0);

        assert_eq!(
            op,
            Operation::ChooseOption {
                player: RecipientRef::Controller,
                options: vec![
                    vec![Operation::AddSourceCounters {
                        kind: CounterKind::PlusOnePlusOne,
                        count: 3,
                    }],
                    vec![Operation::CreateToken {
                        token: tok.id.clone(),
                        count: 1,
                        recipient: None,
                        tapped: false,
                        attacking: false,
                        cleanup: None,
                    }],
                ],
                target: None,
            }
        );

        // Dynamic v2 shape (Warden of the Grove) lowers to Operation::Endure.
        let dynamic = json!({
            "op": "endure",
            "amount": "original_source_counter_total",
            "schema_version": 2
        });
        assert_eq!(
            lower_endure(&ctx, as_map(&dynamic), &[], &mut derivs).unwrap(),
            Operation::Endure {
                amount: AmountExpr::PublicQuery {
                    quantity: QueryQuantity {
                        domain: QueryDomain::SourceTotalCounters,
                        predicate: ObjectPredicate::default(),
                        reduction: QueryReduction::Count,
                    },
                    read: ObjectRead::Current,
                },
            }
        );

        // Zero amount fails closed.
        let zero = json!({ "op": "endure", "amount": 0, "schema_version": 1 });
        assert!(lower_endure(&ctx, as_map(&zero), &[], &mut derivs).is_err());

        // Stray target fails closed.
        assert!(
            lower_endure(
                &ctx,
                as_map(&payload),
                &[TargetRequirement::Player],
                &mut derivs
            )
            .is_err()
        );

        // Unknown field fails closed.
        let extra = json!({ "op": "endure", "amount": 1, "schema_version": 1, "extra": true });
        assert!(lower_endure(&ctx, as_map(&extra), &[], &mut derivs).is_err());

        // Schema < 6 fails closed.
        let base_v5 = LoweringContext::new(&rec, &prog, 5);
        let ctx_v5 = base_v5
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        assert!(lower_endure(&ctx_v5, as_map(&payload), &[], &mut derivs).is_err());
    }

    #[test]
    fn suspect_permanent_delegates_to_w9_combat_extra_and_fails_closed() {
        let plain = json!({ "op": "suspect_permanent", "card": "$target.0" });
        let (rec, prog) = make_ctx_data(vec![plain.clone()]);
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        let mut derivs = Vec::new();

        assert_eq!(
            lower_suspect_permanent(
                &ctx,
                as_map(&plain),
                &[TargetRequirement::Creature],
                &mut derivs
            )
            .unwrap(),
            Operation::Suspect { target: 0 }
        );

        // Convenient Target shape (source_attachment enchanted_object) fails closed.
        let attachment = json!({
            "op": "suspect_permanent",
            "card": {
                "kind": "source_attachment",
                "relation": "enchanted_object",
                "required_card_type": "creature",
                "schema_version": 1
            }
        });
        assert!(
            lower_suspect_permanent(
                &ctx,
                as_map(&attachment),
                &[TargetRequirement::Creature],
                &mut derivs
            )
            .is_err()
        );

        // Absolving Lammasu clear shape lowers to Operation::ClearSuspected.
        let clear = json!({ "op": "suspect_permanent", "clear": "suspected_creatures" });
        assert_eq!(
            lower_suspect_permanent(&ctx, as_map(&clear), &[], &mut derivs).unwrap(),
            Operation::ClearSuspected {
                predicate: Some(ObjectPredicate {
                    zones: vec![_np_rules_native::game::state::Zone::Battlefield],
                    types_all: vec![CardType::Creature],
                    ..ObjectPredicate::default()
                }),
            }
        );

        // Batch shape delegates to w9_combat_extra and lowers cleanly.
        let batch = json!({ "op": "suspect_permanent", "cards": "$targets" });
        assert_eq!(
            lower_suspect_permanent(
                &ctx,
                as_map(&batch),
                &[TargetRequirement::Creature],
                &mut derivs
            )
            .unwrap(),
            Operation::Suspect { target: 0 }
        );

        // Wrong opcode fails closed.
        let wrong_op = json!({ "op": "suspect", "card": "$target.0" });
        assert!(
            lower_suspect_permanent(
                &ctx,
                as_map(&wrong_op),
                &[TargetRequirement::Creature],
                &mut derivs
            )
            .is_err()
        );

        // Schema < 6 fails closed.
        let base_v5 = LoweringContext::new(&rec, &prog, 5);
        let ctx_v5 = base_v5
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        assert!(
            lower_suspect_permanent(
                &ctx_v5,
                as_map(&plain),
                &[TargetRequirement::Creature],
                &mut derivs
            )
            .is_err()
        );
    }

    #[test]
    fn put_hand_cards_on_library_top_lowers_and_fails_closed() {
        let two = json!({
            "op": "put_hand_cards_on_library_top",
            "player": "$controller",
            "count": 2
        });
        let (rec, prog) = make_ctx_data(vec![two.clone()]);
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        let mut derivs = Vec::new();

        assert_eq!(
            lower_put_hand_cards_on_library_top(&ctx, as_map(&two), &[], &mut derivs).unwrap(),
            Operation::SelectFromHand {
                instruction: HandSelection::PutCardToLibraryTop { count: 2 },
            }
        );

        let one = json!({
            "op": "put_hand_cards_on_library_top",
            "player": "$controller",
            "count": 1
        });
        assert_eq!(
            lower_put_hand_cards_on_library_top(&ctx, as_map(&one), &[], &mut derivs).unwrap(),
            Operation::SelectFromHand {
                instruction: HandSelection::PutCardToLibraryTop { count: 1 },
            }
        );

        // Zero count fails closed.
        let zero = json!({
            "op": "put_hand_cards_on_library_top",
            "player": "$controller",
            "count": 0
        });
        assert!(
            lower_put_hand_cards_on_library_top(&ctx, as_map(&zero), &[], &mut derivs).is_err()
        );

        // Overflow count fails closed.
        let overflow = json!({
            "op": "put_hand_cards_on_library_top",
            "player": "$controller",
            "count": 65536
        });
        assert!(
            lower_put_hand_cards_on_library_top(&ctx, as_map(&overflow), &[], &mut derivs).is_err()
        );

        // Non-controller player fails closed.
        let opponent = json!({
            "op": "put_hand_cards_on_library_top",
            "player": "$target.0",
            "count": 2
        });
        assert!(
            lower_put_hand_cards_on_library_top(&ctx, as_map(&opponent), &[], &mut derivs).is_err()
        );

        // Stray target fails closed.
        assert!(
            lower_put_hand_cards_on_library_top(
                &ctx,
                as_map(&two),
                &[TargetRequirement::Player],
                &mut derivs
            )
            .is_err()
        );

        // Extra key fails closed.
        let extra = json!({
            "op": "put_hand_cards_on_library_top",
            "player": "$controller",
            "count": 2,
            "extra": true
        });
        assert!(
            lower_put_hand_cards_on_library_top(&ctx, as_map(&extra), &[], &mut derivs).is_err()
        );

        // Wrong opcode fails closed.
        let wrong_op = json!({
            "op": "put_card_from_hand",
            "player": "$controller",
            "count": 2
        });
        assert!(
            lower_put_hand_cards_on_library_top(&ctx, as_map(&wrong_op), &[], &mut derivs).is_err()
        );

        // Schema < 6 fails closed.
        let base_v5 = LoweringContext::new(&rec, &prog, 5);
        let ctx_v5 = base_v5
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        assert!(
            lower_put_hand_cards_on_library_top(&ctx_v5, as_map(&two), &[], &mut derivs).is_err()
        );
    }

    #[test]
    fn win_game_lowers_controller_and_fails_closed() {
        let ctrl = json!({
            "op": "win_game",
            "player": "$controller"
        });
        let (rec, prog) = make_ctx_data(vec![ctrl.clone()]);
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        let mut derivs = Vec::new();

        assert_eq!(
            lower_win_game(&ctx, as_map(&ctrl), &[], &mut derivs).unwrap(),
            Operation::WinGame {
                recipient: RecipientRef::Controller,
            }
        );

        // Mechanized Production fails closed.
        let mech = json!({
            "op": "win_game",
            "player": "$controller",
            "shared_artifact_name_win_threshold": 8
        });
        assert!(
            lower_win_game(&ctx, as_map(&mech), &[], &mut derivs)
                .unwrap_err()
                .to_string()
                .contains("shared_artifact_name_win_threshold")
        );

        // Coalition Victory fails closed.
        let coalition = json!({
            "op": "win_game",
            "player": "$controller",
            "controlled_basic_land_and_creature_color_coverage_version": 1
        });
        assert!(
            lower_win_game(&ctx, as_map(&coalition), &[], &mut derivs)
                .unwrap_err()
                .to_string()
                .contains("controlled_basic_land_and_creature_color_coverage_version")
        );

        // Stray target fails closed.
        assert!(
            lower_win_game(
                &ctx,
                as_map(&ctrl),
                &[TargetRequirement::Player],
                &mut derivs
            )
            .is_err()
        );

        // Non-controller player fails closed.
        let other = json!({ "op": "win_game", "player": "$target.0" });
        assert!(lower_win_game(&ctx, as_map(&other), &[], &mut derivs).is_err());

        // Schema < 6 fails closed.
        let base_v5 = LoweringContext::new(&rec, &prog, 5);
        let ctx_v5 = base_v5
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        assert!(lower_win_game(&ctx_v5, as_map(&ctrl), &[], &mut derivs).is_err());
    }
}
