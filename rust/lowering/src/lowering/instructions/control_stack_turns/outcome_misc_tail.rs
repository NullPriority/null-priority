//! Wave 9 misc-tail `win_game` lowering, fail-closed dispatcher, and ranked gap report.

use serde_json::{Map, Value};

use _np_rules_native::game::artifacts::action_targets::TargetRequirement;
use _np_rules_native::game::artifacts::instruction::{Operation, RecipientRef};
use _np_rules_native::game::artifacts::instruction_path::EffectCondition;
use _np_rules_native::game::artifacts::quantity::{
    ConditionSubject, PublicCondition, QueryDomain, QueryQuantity, QueryReduction, ZoneScope,
};
use _np_rules_native::game::artifacts::{CardType, ControllerRelation, ObjectPredicate, TokenDefinition};
use _np_rules_native::game::state::Zone;

use crate::lowering::context::{LoweringContext, LoweringResult, err, str_field};

/// One ranked gap row mined from `master_queue_w5.json` and `corpus_enriched_jsonl`.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub(crate) struct MiscTailGap {
    pub(crate) opcode: &'static str,
    pub(crate) tier: &'static str,
    pub(crate) distinct: u32,
    pub(crate) solo: u32,
    pub(crate) corpus_cards: u32,
    pub(crate) owner: &'static str,
    pub(crate) blocker: &'static str,
}

/// Complete ranked gap report for remaining misc-tail opcodes NOT covered by
/// sibling waves or already-landed helpers, sorted by `(distinct DESC, solo DESC)`.
pub(crate) const MISC_TAIL_GAP_REPORT: &[MiscTailGap] = &[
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
        opcode: "inspect_target_library",
        tier: "P2_10_49",
        distinct: 12,
        solo: 12,
        corpus_cards: 12,
        owner: "lowering/instructions.rs",
        blocker: "requires private target-library inspection Operation",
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
        blocker: "PARTIALLY CLOSED HERE (20/22 {op:\"win_game\", player:\"$controller\"} via lower_win_game -> Operation::WinGame); exact copy-then-win upkeep uses the maximum controlled artifact name count; Coalition Victory remains held",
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
pub(crate) fn is_already_lowered_elsewhere(op: &str) -> bool {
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

/// Lower closed `win_game` instructions (20/22 corpus cards: Near-Death
/// Experience, Halo Fountain, Jace Wielder of Mysteries, etc.) into
/// [`Operation::WinGame`].
///
/// Closed schema (v6+):
/// - Exact keys: `["op", "player"]`
/// - `player`: `"$controller"`
/// - `targets`: empty
///
/// Evaluate the printed coverage and shared-name thresholds as distinct win conditions.
pub(crate) fn lower_win_game(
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
        use _np_rules_native::game::artifacts::instruction_path::EffectCondition;
        use _np_rules_native::game::artifacts::quantity::{
            ConditionSubject, PublicCondition, QueryDomain, QueryQuantity, QueryReduction,
        };
        use _np_rules_native::game::artifacts::{CardType, ControllerRelation, ObjectPredicate};
        use _np_rules_native::game::state::Zone;
        use serde_json::json;

        let ability = ctx.current_ability.ok_or_else(|| err("shared name win lacks its upkeep source"))?;
        let exact = json!({"op":"win_game","player":"$controller","shared_artifact_name_win_threshold":8});
        let source_condition = json!({"all":[
            {"field":"player","op":"eq","value":"$source.controller"},
            {"field":"step","op":"eq","value":"upkeep"}
        ]});
        if exact.as_object() != Some(map) || ctx.current_instruction_index != Some(1)
            || ctx.has_instruction_children() || ctx.current_mode.is_some()
            || ability.event != "step.begin" || ability.active_zone != "battlefield"
            || ability.event_condition.as_ref() != Some(&source_condition)
            || ability.target_schema.is_some() || !ability.modes.is_empty()
            || !["effect.player.game_win", "token.creation.fixed_copy",
                "resolution.effect.enchanted_artifact_copy_shared_name_win"]
                .into_iter().all(|cap| ctx.has_capability(cap))
            || !matches!(ability.effects.as_slice(), [copy, win] if *win == exact
                && copy["op"] == "create_token" && copy["quantity"] == 1
                && copy["controller"] == "$controller"
                && copy["copy_spec"]["origin"] == "source_attachment"
                && copy["copy_spec"]["attachment_kind"] == "enchanted"
                && copy["copy_spec"]["attachment_reference"] == json!({
                    "kind":"source_attachment","relation":"enchanted_object",
                    "required_card_type":"artifact","schema_version":2
                }))
        {
            return Err(err("shared artifact name win requires the exact controller upkeep after its enchanted artifact copy"));
        }
        return Ok(Operation::Conditional {
            condition: EffectCondition::PublicCondition(PublicCondition::QuantityAtLeast {
                subject: ConditionSubject::Source,
                quantity: QueryQuantity {
                    domain: QueryDomain::Battlefield,
                    predicate: ObjectPredicate {
                        zones: vec![Zone::Battlefield], types_all: vec![CardType::Artifact],
                        controller: ControllerRelation::ContextController, ..Default::default()
                    },
                    reduction: QueryReduction::MaximumNameCount,
                },
                minimum: 8,
            }),
            then_body: vec![Operation::WinGame { recipient: RecipientRef::Controller }],
            else_body: Vec::new(),
        });
    }
    const COVERAGE: &str = "controlled_basic_land_and_creature_color_coverage_version";
    if map.contains_key(COVERAGE) {
        require_exact_keys(map, &["op", "player", COVERAGE], "win_game")?;
        if map[COVERAGE].as_u64() != Some(1)
            || str_field(map, "player") != Some("$controller")
            || !crate::lowering::context::is_spell_source(ctx)
            || ctx.has_instruction_children()
            || ctx.current_mode.is_some()
            || !ctx.current_ability.is_some_and(|ability| {
                ability.has_capability("effect.player.game_win")
                    && ability.has_capability("resolution.effect.public_condition")
                    && matches!(ability.effects.as_slice(), [node] if node.as_object() == Some(map))
            })
        {
            return Err(err("win_game needs its exact v1 controlled coverage spell"));
        }
        return Ok(Operation::Conditional {
            condition: EffectCondition::PublicCondition(PublicCondition::All {
                conditions: vec![
                    PublicCondition::QuantityAtLeast {
                        subject: ConditionSubject::Source,
                        quantity: QueryQuantity {
                            domain: QueryDomain::BasicLandTypes { scope: ZoneScope::Controller },
                            predicate: ObjectPredicate {
                                zones: vec![Zone::Battlefield],
                                types_all: vec![CardType::Land],
                                ..ObjectPredicate::default()
                            },
                            reduction: QueryReduction::Count,
                        },
                        minimum: 5,
                    },
                    PublicCondition::QuantityAtLeast {
                        subject: ConditionSubject::Source,
                        quantity: QueryQuantity {
                            domain: QueryDomain::Battlefield,
                            predicate: ObjectPredicate {
                                zones: vec![Zone::Battlefield],
                                types_all: vec![CardType::Creature],
                                controller: ControllerRelation::ContextController,
                                ..ObjectPredicate::default()
                            },
                            reduction: QueryReduction::DistinctColors,
                        },
                        minimum: 5,
                    },
                ],
            }),
            then_body: vec![Operation::WinGame { recipient: RecipientRef::Controller }],
            else_body: vec![],
        });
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
pub(crate) fn lower_misc_tail_fail_closed(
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
    fn win_game_coverage_requires_the_exact_resolving_spell() {
        for (version, enable, accepted) in [(1, true, true), (2, true, false), (1, false, false)] {
            let node = json!({
                "op": "win_game", "player": "$controller",
                "controlled_basic_land_and_creature_color_coverage_version": version
            });
            let (record, mut program) = make_ctx_data(vec![node.clone()]);
            let ability = &mut program.abilities[0];
            ability.capability_dependencies.push("effect.player.game_win".into());
            if enable {
                ability.capability_dependencies.push("resolution.effect.public_condition".into());
            }
            let ctx = LoweringContext::new(&record, &program, 6)
                .for_ability(&program.abilities[0]).unwrap().for_instruction(0);
            let lowered = lower_win_game(&ctx, as_map(&node), &[], &mut Vec::new());
            assert_eq!(lowered.is_ok(), accepted);
            if let Ok(operation) = lowered {
                operation.validate().unwrap();
                assert!(matches!(operation, Operation::Conditional {
                    condition: EffectCondition::PublicCondition(PublicCondition::All { conditions }),
                    then_body, else_body,
                } if conditions.len() == 2 && else_body.is_empty()
                    && then_body == [Operation::WinGame { recipient: RecipientRef::Controller }]));
            }
        }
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

        // A shared-name win outside its exact controller upkeep fails closed.
        let mech = json!({
            "op": "win_game",
            "player": "$controller",
            "shared_artifact_name_win_threshold": 8
        });
        assert!(
            lower_win_game(&base, as_map(&mech), &[], &mut derivs)
                .unwrap_err()
                .to_string()
                .contains("shared name win lacks its upkeep source")
        );
        let wrong_source = "shared artifact name win requires the exact controller upkeep after its enchanted artifact copy";
        assert_eq!(lower_win_game(&ctx, as_map(&mech), &[], &mut derivs)
            .unwrap_err().message, wrong_source);

        let copy = json!({
            "op": "create_token", "quantity": 1, "controller": "$controller",
            "copy_spec": {
                "origin": "source_attachment", "attachment_kind": "enchanted",
                "attachment_reference": {"kind":"source_attachment","relation":"enchanted_object",
                    "required_card_type":"artifact","schema_version":2},
                "cleanup":"none", "keyword_duration":"zone_object", "schema_version":10,
                "temporary_keywords":[],
                "exception":{"schema_version":1,"add_ability_fragments":[],"add_card_types":[],
                    "add_keywords":[],"add_subtypes":[],"colors":null,"creature_subtypes":null,
                    "power":null,"remove_legendary":false,"toughness":null}
            }
        });
        let (upkeep_record, mut upkeep_program) = make_ctx_data(vec![copy, mech.clone()]);
        let ability = &mut upkeep_program.abilities[0];
        ability.event = "step.begin".into();
        ability.active_zone = "battlefield".into();
        ability.destination = None;
        ability.event_condition = Some(json!({"all": [
            {"field":"player","op":"eq","value":"$source.controller"},
            {"field":"step","op":"eq","value":"upkeep"}
        ]}));
        ability.capability_dependencies = [
            "effect.player.game_win", "token.creation.fixed_copy",
            "resolution.effect.enchanted_artifact_copy_shared_name_win",
        ].map(str::to_owned).to_vec();
        let lower_upkeep = |program: &CardProgram| {
            let ctx = LoweringContext::new(&upkeep_record, program, 6)
                .for_ability(&program.abilities[0]).unwrap().for_instruction(1);
            lower_win_game(&ctx, as_map(&mech), &[], &mut Vec::new())
        };
        assert_eq!(lower_upkeep(&upkeep_program).unwrap(), Operation::Conditional {
            condition: EffectCondition::PublicCondition(PublicCondition::QuantityAtLeast {
                subject: ConditionSubject::Source,
                quantity: QueryQuantity {
                    domain: QueryDomain::Battlefield,
                    predicate: ObjectPredicate {
                        zones: vec![Zone::Battlefield], types_all: vec![CardType::Artifact],
                        controller: ControllerRelation::ContextController, ..Default::default()
                    },
                    reduction: QueryReduction::MaximumNameCount,
                },
                minimum: 8,
            }),
            then_body: vec![Operation::WinGame { recipient: RecipientRef::Controller }],
            else_body: Vec::new(),
        });
        upkeep_program.abilities[0].effects[0]["copy_spec"]["attachment_reference"]["required_card_type"] = json!("creature");
        assert_eq!(lower_upkeep(&upkeep_program).unwrap_err().message, wrong_source);

        // A detached coverage rider is insufficient.
        let coalition = json!({
            "op": "win_game",
            "player": "$controller",
            "controlled_basic_land_and_creature_color_coverage_version": 1
        });
        assert!(lower_win_game(&ctx, as_map(&coalition), &[], &mut derivs).is_err());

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
