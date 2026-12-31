// W7_HOOKLIST:
//   lowering/mod.rs:
//     mod w7_inst_draw_hand;
//   lowering/instructions.rs (OPCODE_TABLE / fallback delegation):
//     ("put_card_from_hand", ...) -> fallback to super::w7_inst_draw_hand::lower_put_card_from_hand_targeted
//       when lower_put_card_from_hand returns Err and targets is non-empty (closes Broken Bond, dist=2, solo=2)
//     ("apply_if_public_condition", ...) -> fallback to super::w7_inst_draw_hand::lower_kicked_conditional_general
//       when lower_conditional fails the preceding-bounce check on kicked_cast v1 (closes Protect the Negotiators, dist=2, solo=2)
//     ("choose_cards_apnap", ...) -> fallback to super::w7_inst_draw_hand::lower_choose_cards_apnap_target_info
//       when lower_choose_cards_apnap_base rejects `players` containing `target_owner_information` v1,
//       `target_controller_information` v1, or `"$target.current_controller.0"` (closes Recoil,
//       Assassin's Strike, Dismal Failure)
//     ("fixed_hand_inspection", ...) -> delegate to super::w7_inst_draw_hand::lower_fixed_hand_inspection_delegate
//       (validates V6+ shapes via w8_hand_inspection::validate_fixed_hand_inspection, then
//       delegates strictly to w9_hand_inspection::lower_hand_inspection_opcode; verified fail-closed)
//     ("discard_hands_then_draw", ...) -> super::w7_inst_draw_hand::lower_discard_hands_then_draw_none
//       (validates V6+ via w8_lib_impulsive::parse_discard_hands_then_draw; lowers strictly lossless
//       Standard { reduction: None, offset: 0 } to Operation::DiscardHands { players, random_count: None },
//       closing Myojin of Night's Reach; all other reductions/offsets/prompts fail closed)
//   NOTE: Do NOT wire the verified_fail_closed items; they require missing Operation /
//   HandSelection / ApnapSelection / RecipientRef / OptionalPaymentCost / InterveningCondition
//   or effects/admission.rs / effects/batch.rs variants documented below.

//! Wave 7M standalone lowering helpers and full corpus audit for `w7_inst_draw_hand`
//! (33 items, `dist=293`).
//!
//! ## Closed on existing `Operation` + `effects/admission.rs` (2 items, `dist=4`, `cards_est=4`)
//! 1. `lower_put_card_from_hand_targeted` (`Broken Bond`, dist=2, solo=2):
//!    `Operation::SelectFromHand { instruction: HandSelection::PutLand | HandSelection::PutLandTapped }`
//!    is already admitted by `effects/admission.rs` (line 1552) without requiring `targets.is_empty()`.
//!    The existing `lower_put_card_from_hand` rejected `!targets.is_empty()`, blocking targeted spells
//!    with a hand-land rider (`Destroy target artifact or enchantment. You may put a land card from
//!    your hand onto the battlefield.`). `library_top` still requires no targets; `tapped: true` still
//!    requires schema version 6+; exact keys, `$controller`, and the exact hand-land predicate are
//!    enforced strictly.
//! 2. `lower_kicked_conditional_general` (`Protect the Negotiators`, dist=2, solo=2):
//!    `Operation::Conditional { condition: EffectCondition::PaidKicker, then_body, else_body: [] }`
//!    is already admitted by `effects/admission.rs` (lines 1765-1776) for `version >= 6` whenever the
//!    spell has `costs.kicker.is_some()` and `!then_body.is_empty()` (with `Operation::CreateToken`
//!    admitted at `depth > 0`, line 1780). The existing `lower_conditional` forced `idx != 0` and a
//!    preceding `bounce` on `$target.0`. This helper validates the exact V6 kicked-cast envelope and
//!    lowers the single child via `super::instructions::lower_instruction_with_derivatives` with
//!    `InstructionBranch::Then`.
//!
//! ## Wave 8 Audit & Additions (`np_project_v6_wave7_final`)
//! - `choose_cards_apnap has unsupported player entry` (83 hits in `results.jsonl`):
//!   - **Closed via existing `Operation::ChooseCardsApnap` (`lower_choose_cards_apnap_target_info`):**
//!     - `target_owner_information` v1 (`Recoil`, 1 hit) -> `RecipientRef::TargetOwner { slot: 0 }`
//!     - `target_controller_information` v1 (`Assassin's Strike`, 2 hits) -> `RecipientRef::TargetController { slot: 0 }`
//!     Both are already validated by `ApnapSelection::validate()`, admitted by `effects/admission.rs`
//!     for permanent targets (`schema_version >= 6`), and executed by `effects/batch.rs` +
//!     `effects/private_selection.rs`.
//!   - **Verified `fail_closed` (80 hits, hub-blocked — see `phase6_prep/patches/draw_hand_hub_wires.md`):**
//!     - `$context.target` (37, `Chilling Apparition` etc.), `$context.defending_player` (24, `Kibo, Uktabi Prince` etc.),
//!       `$context.player` (12, `Ruthless Winnower` etc.), `$context.previous_controller` (3), `$context.controller` (2):
//!       `RecipientRef::ContextPlayer` IS wired in `effects/bindings.rs` (L224, L401, L428) and `effects/batch.rs` (L695),
//!       but `artifacts/instruction.rs::is_player_recipient()` (L28-L40) omits `RecipientRef::ContextPlayer`, so
//!       `ApnapSelection::validate()` (`artifacts/private_selection.rs:495`) and `effects/admission.rs:98` reject it.
//!       Additionally, `effects/batch.rs::Binding::context_player_from_event()` omits `ControlChanged` / `ZoneChanged`
//!       (and `TriggerContext::SubscribedZone`) needed for `$context.previous_controller`.
//!     - `$target.current_controller.0` (1, `Dismal Failure`): **NOW CLOSED** in
//!       `lower_choose_cards_apnap_target_info` — `effects/admission/targets.rs:20-27` now admits
//!       `RecipientRef::TargetController { slot: 0 }` for `StackSpell`, `StackSpellOrAbility`, and
//!       `StackAbility` targets (as well as permanent targets), and `effects/batch.rs:640-658`
//!       resolves live or countered stack snapshots. `TargetOwner` remains permanent-only.
//!
//! ## `phase6_wave6_mega_3_final` Remaining Blocker Audit (`results.jsonl`, 380 findings / 374 cards / 108 reasons)
//! Exact top remaining draw/discard/hand-selection `blocked_native` counts:
//! - `unsupported ability envelope for event "draw"` (31, `Phial of Galadriel`, `Teferi's Ageless Insight`): hub event envelope.
//! - `put_card_from_hand requires controller's hand land query` (22, `Goblin Lackey`, `Stoneforge Mystic`): `HandSelection` has no predicated nonland `PutPermanent`.
//! - `draw requires $controller and bounded target scope` (21, `Well of Ideas`, `Together as One`, `Combat Tutorial`): multi-target/dynamic/context-player draw admission.
//! - `apply_if_public_condition has unsupported field condition_target` (17, `Tezzeret, Cruel Captain`).
//! - `choose_objects ... bounded_hand_cast` (14, `Gandalf, Party Guest`, `Electrodominance`).
//! - `choose_cards_apnap ... any_number_sacrifice_result` (14, `God-Eternal Bontu`, `Pitiless Carnage`).
//! - `unsupported effect instruction opcode discard_draw_up_to` (12, `Colossus of the Blood Age`).
//! - `offer_draw requires an untargeted V5+ self-death trigger or V6+ battlefield damage trigger` (12, `Tempt with Bunnies`).
//! - `choose_cards_apnap count must be a positive u16` (11 findings / 10 cards, `Rush of Dread`, `Wrench Mind`, `Death Cloud`): dynamic/alternative `count`.
//! - `discard_hands_then_draw (reduction=Own, offset=0)` (11, `Decaying Time Loop`, `Tolarian Winds`); `(Own, offset=1)` (3, `Heartwarming Redemption`); `(Greatest, offset=0)` (3, `Windfall`); `(Own, offset=-1)` (1, `Dark Deal`); `players` `$context.defending_player` (1, `Robber Fly`); `PromptedCount` (1, `Occult Epiphany`).
//! - `unsupported effect instruction opcode put_cards_from_hand` (8, `Michelangelo, Improviser`).
//! - `choose_cards_apnap ... greatest_power_sacrifice` (8, `Consecrate // Consume`).
//! - `choose_cards_apnap ... action Some("library_top")` (7, `Chittering Rats`).
//! - `dynamic targeted draw requires Operation::DrawForAmount` (7, `Monumental Corruption`, `Stroke of Genius`).
//! - `unsupported ability envelope for event "card.discarded.opponent_effect.self"` (7, `Sand Golem`).
//! - `card.discarded.batch` requires `OneOrMore` discard batch support on `Timing::Discard` (7, `Inti, Seneschal of the Sun`).
//! - `return_permanent_targets_to_owner_hand` `maximum_targets=2` (6, `Horses of the Bruinen`); `announced_target_count` (2, `Scapegoat`); `AnyNumber` (2, `The Theorist`); `maximum_targets=3` (2, `Sea God's Revenge`); `Fixed(2)` (1, `Run Away Together`); `maximum_targets=6` (1, `Aether Gale`).
//! - `put_card_from_hand` unexpected `followup`/`schema_version` (6, `Spelunking`, `Cultivator Colossus`).
//! - `rule.cleanup.fixed-hand-size-setting.v1` missing `condition` (6, `Doctor Octopus, Master Planner`).
//! - `choose_cards_apnap`: `entry_clash` (5), `declined_life_loss` (5), `target_sacrifice_toughness_life` (4), `selected_discard_draw_result` (3), `$context.defending_player` non-attack event (3, `Alley Grifters`), `$targets` (2, `Cabal Conditioning`, `Tinybones Joins Up`), `$target_group.clause_0.0` (1, `Eriette's Whisper`), `$target_group.target_0.0` (1, `Down // Dirty`), `$context.controller` (1, `Tainted Aether` — missing `ZoneChanged`/`ControlChanged` in `batch.rs::context_player`), `players` selector (1, `Tectonic Hellion`).
//! - `offer_optional_whole_hand_redraw` (5, `Ruin Grinder`), `fixed_hand_putback` (4, `Amass the Components`), `draw` missing `private` key (4, `Inspiring Refrain`, `Paladin Elizabeth Taggerdy`), `unlimited hand size` extra fields (4, `Price of Knowledge`), `schedule_controller_next_draw_replacement` (4, `Words of Waste`), `etb_hand_exile_until_ltb` (4, `Brain Maggot`), `controller_hand_advantage` (4, `Secretkeeper`), `etb_sacrifice_unless_random_discard` (3, `Minotaur Explorer`).
//! - `discard_random_cards`: dynamic `count` outside `1..=4` (2, `Mind Shatter`, `Mind Twist`), `$context.target` (2, `Hypnotic Specter`), `$context.player` (1, `Bottomless Pit`), `$context.defending_player` (1, `Corrupt Official`).
//! - `reveal_hand_draw_per_match` (2, `Baleful Stare`), `draw_with_actions` (2, `Fa'adiyah Seer`), `each_player_draw_up_to_or_gain_life` (2, `Truce`), `return_graveyard_targets_to_owner_hand` 5 slots (1, `All Suns' Dawn`).
//! - Note: `fixed_hand_inspection` now has **0** `blocked_native` findings in `phase6_wave6_mega_3_final`.
//!     - `$target_group.clause_0.0` (1, `Eriette's Whisper`): `RecipientRef::TargetControllers` IS admitted and wired
//!       in `effects/bindings.rs` (L163, L400, L427) and `effects/batch.rs` (L696), but requires `Target::Object`
//!       targets — whereas `Eriette's Whisper`'s clause 0 is a `Target::Player` opponent (`AnnouncedPlayerSet` /
//!       `OpponentGroup`, which are implemented in `bindings.rs:193,398-399` but not yet wired in `batch.rs:701`).
//! - `fixed_hand_inspection` (71 hits in `results.jsonl`, e.g. `Gix's Caress`, `Thoughtcutter Agent`):
//!   - Delegated cleanly via `lower_fixed_hand_inspection_delegate` to
//!     `super::w9_hand_inspection::lower_hand_inspection_opcode` (verified fail-closed: `Operation`,
//!     `HandSelection`, and `ApnapSelection` have no opponent-hand reveal/look/observe/choose/play-tax variant).
//!
//! ## Audited `verified_fail_closed` (31 items, `dist=289`)
//! - `fixed_hand_inspection` (70, `Gix's Caress`): no `Operation` for opponent-hand reveal/choose/discard/exile/observe (see `w9_hand_inspection.rs`).
//! - `return_permanent_targets_to_owner_hand` (58, `Scapegoat`): `Operation::ReturnToHand` is single-target only; missing variable/any-number multi-target variant.
//! - `discard_hands_then_draw` (18, `Heartwarming Redemption`): `Operation::DiscardHands` lacks discarded-count capture and draw-with-offset.
//! - `put_card_from_hand` nonland (17, `Stoneforge Mystic`): `HandSelection` has no predicated `PutPermanent { predicate }` variant.
//! - `look_top_shared_type_reveal` (14, `Pyroclast Consul`): Kinship missing `LibraryInstruction` / `Operation` variant.
//! - `choose_objects` `bounded_hand_cast` (12, `Gandalf, Party Guest`): no `Operation` for free-cast from hand bounded by dynamic MV.
//! - `choose_cards_apnap` `alternative_discard_count` (11, `Thirst for Identity`): `ApnapSelection.count` is `u16`, not an alternative-quality enum.
//! - `discard_draw_up_to` (10, `Colossus of the Blood Age`): no `Operation` for discard any number then draw discarded+offset.
//! - `card.discarded.batch` (7, `Inti, Seneschal of the Sun`): missing `OneOrMore` batch support on `Timing::Discard`.
//! - `discard_cards` announced-X additional cost (7, `Aether Tide`): missing v3 announced-X discard additional cost descriptor.
//! - `put_cards_from_hand` (6, `Michelangelo, Improviser`): `HandSelection` has no multi-card predicated put variant.
//! - `controller_hand_count_at_most` (6, `Doctor Octopus, Master Planner`): missing `events::InterveningCondition` variant (plus `controller_end_step_hand_refill`).
//! - `fixed_hand_putback` (4, `Amass the Components`): `HandSelection` has `PutCardToLibraryTop`, no `PutCardToLibraryBottom`.
//! - `schedule_controller_next_draw_replacement` (4, `Words of Waste`): no `Operation` for scheduling a next-draw replacement shield.
//! - `etb_hand_exile_until_ltb` (4, `Brain Maggot`): no `Operation` for opponent-hand exile-until-LTB (see `w9_hand_inspection.rs`).
//! - `controller_hand_advantage` (4, `Secretkeeper`): missing turn-history/continuous metric `controller_hand_advantage`.
//! - `offer_optional_payment` `return_owner_hand` (4, `Temur Sabertooth`): missing `OptionalPaymentCost` variant for returning another permanent to owner's hand.
//! - `offer_optional_whole_hand_redraw` (4, `Ruin Grinder`): no `Operation` for each-player optional discard hand & draw N.
//! - `etb_sacrifice_unless_random_discard` (3, `Minotaur Explorer`): no `Operation` for sacrifice-unless-random-discard.
//! - `(activate, hand)` (3, `Spinewoods Armadillo`): event/zone `(activate, hand)` not admitted beyond cycling.
//! - `controller_hand_count_at_least` (3, `Thumbscrews`): missing `events::InterveningCondition` variant.
//! - `(card.discarded, battlefield)` (2, `Curator of Mysteries`): event/zone `(card.discarded, battlefield)` not admitted.
//! - `announced_revealed_permanents` (2, `Saheeli's Directive`): no `Operation` for reveal top X, put MV<=X matching permanents onto battlefield, rest to graveyard.
//! - `discard_random_cards` dynamic `count` (2, `Mind Shatter`): `Operation::DiscardHands.random_count` is `Option<u8>`, no `AmountExpr`.
//! - `reveal_hand_draw_per_match` (2, `Baleful Stare`): no `Operation` variant (see `w9_hand_inspection.rs`).
//! - `choose_cards_apnap` `selected_discard_draw_result` (2, `Scythe Specter`): `ApnapSelection` has no greatest-MV discard-loss follow-up.
//! - `discard_random_cards` `$context.target` (2, `Hypnotic Specter`): `RecipientRef` has no event-bound `$context.target` variant.
//! - `return_graveyard_targets_to_owner_hand` variable-X (2, `Shattered Crypt`): no variable-X return-graveyard-targets `Operation`.
//! - `draw` `target_controller_information` (2, `Ob Nixilis, the Hate-Twisted`): `effects/admission.rs:1392` only admits `TargetController` draw via `is_retained_draw_body` (nonland exile -> draw 1).
//! - `draw_with_actions` (2, `Fa'adiyah Seer`): no `Operation` for draw + reveal + conditional discard.
//! - `each_player_draw_up_to_or_gain_life` (2, `Truce`): no `Operation` for each-player up-to-N draw with life-per-skipped.
//!
//! ## Wave 5 Survey Hits #3/#7/#9/#10/#14 Audit (`corpus_enriched_jsonl`, 0 AST-representable)
//! Checked all 77 shards against `LibrarySelection` (including Wave 3 variants
//! `TopAllMatchingToHandAndRest`, `TopOptionalSlotsToHandAndRest`, `TopToHandAndTop`,
//! `TopOptionalGraveyard`), `LibraryInstruction`, and `Operation`. **0 shapes** can be
//! losslessly lowered to existing AST; all 5 opcodes already have schema-v6-gated
//! fail-closed validators in `w9_scry_surveil_mill.rs` backed by `w8_lib_impulsive.rs`:
//! - `variable_library_selection` (23 survey hits; 25 corpus nodes / 24 cards):
//!   every `LibrarySelection` variant takes a fixed `u16` look count; minimal AST gap is
//!   a dynamic `AmountExpr` look-count variant (`public_query_effect_amount` /
//!   `scalar_effect_amount` / `cast_x_effect_amount` / `actual_cast_mana_total`) with
//!   `selected_destination` (`hand` [18], `library_top` [4], `battlefield` [2]) and
//!   optional `kicked` guard (`Consult the Star Charts` [1]).
//! - `exile_fixed_library_tops_and_cast` (21 survey hits; 29 corpus nodes / 26 cards):
//!   `LibraryInstruction::ExileTopAndPermit` permits ALL exiled cards with a bounded
//!   `ImpulseDuration` (`UntilEndOfNextTurn | ThisTurn | UntilNextEndStep`); minimal AST
//!   gap is chosen-subset impulse exile (`controller_chosen_impulse` [12],
//!   `opponent_chosen_impulse` [2]), no-expiry duration (`controller_resolving_play` [1],
//!   `Dungeon of the Mad Mage`), and multi-library/linked/decline/die-limit variants (14).
//! - `reveal_until_library_selection` (19 survey hits; 26 corpus nodes / 26 cards):
//!   minimal AST gap is `LibrarySelection::RevealUntil` (`Standard` [22] with
//!   `stop_count: u16 | $x`, `matching | all_revealed`, `hand | battlefield`,
//!   `entry_tapped`, `remainder_destination`; `ExileCount` [2]; `Bare` [1];
//!   `GroupedAssimilation` [1]).
//! - `choose_owner_library_position` (19 survey hits; 24 corpus nodes / 21 cards):
//!   all 24 nodes share one exact shape (`card: "$target.0"`,
//!   `player: target_owner_information v1 index 0`, `schema_version: 1`); minimal AST
//!   gap is owner-chosen top/bottom on `Operation::MoveToOwnerLibrary` (currently fixed
//!   `LibraryPosition`).
//! - `exile_top_library_card` (17 survey hits; 20 corpus nodes / 18 cards):
//!   `LibraryInstruction::ExileTopAndPermit` always grants cast permission for the
//!   controller's library; minimal AST gap is plain `LibraryInstruction::ExileTop { player }`
//!   without cast permission (`Plain` [11]: 9 `$context.target` Ingest + 2 `$controller`),
//!   plus linked play-from-exile variants (9: `linked_exile_play` [2],
//!   `play_until_next_exile_by_actor` [2], `linked_color_cast_exile` [2],
//!   `shared_turn_exile` [2], `linked_landfall_play` [1]).

use serde_json::{Map, Value};

use _np_rules_native::game::artifacts::action_targets::TargetRequirement;
use _np_rules_native::game::artifacts::instruction::Operation;
use _np_rules_native::game::artifacts::instruction_path::{EffectCondition, InstructionBranch};
use _np_rules_native::game::artifacts::recipient::RecipientRef;
use _np_rules_native::game::artifacts::{
    ApnapAction, ApnapSelection, ApnapZone, CardType, HandSelection, ObjectPredicate,
    TokenDefinition,
};
use _np_rules_native::game::state::Zone;

use super::context::{LoweringContext, LoweringResult, err, str_field, as_u16};
use super::predicates::lower_object_predicate_ext;

use super::context::require_exact_keys_in_label as require_exact_keys;

fn req_bool(map: &Map<String, Value>, key: &str, label: &str) -> LoweringResult<bool> {
    map.get(key)
        .ok_or_else(|| err(format!("{label} missing required field `{key}`")))?
        .as_bool()
        .ok_or_else(|| err(format!("{label}.{key} must be a boolean")))
}

fn as_positive_u16(val: &Value) -> Option<u16> {
    as_u16(val).filter(|&n| n > 0)
}

fn is_battlefield_only(predicate: &ObjectPredicate) -> bool {
    predicate.zones == [Zone::Battlefield]
}

fn is_permanent_target(requirement: &TargetRequirement) -> bool {
    match requirement {
        TargetRequirement::Creature
        | TargetRequirement::CreatureOrPlaneswalker
        | TargetRequirement::Planeswalker
        | TargetRequirement::Battle => true,
        TargetRequirement::Object { predicate } => is_battlefield_only(predicate),
        TargetRequirement::ObjectAlternatives { predicates } => {
            !predicates.is_empty() && predicates.iter().all(is_battlefield_only)
        }
        _ => false,
    }
}

fn is_stack_target(requirement: &TargetRequirement) -> bool {
    matches!(
        requirement,
        TargetRequirement::StackSpell { .. }
            | TargetRequirement::StackSpellOrAbility { .. }
            | TargetRequirement::StackAbility { .. }
    )
}

fn require_event_zone_in(
    ctx: &LoweringContext<'_>,
    allowed: &[(&str, &str)],
) -> LoweringResult<()> {
    let ab = ctx
        .current_ability
        .ok_or_else(|| err("instruction lacks its checked source ability"))?;
    if allowed.contains(&(ab.event.as_str(), ab.active_zone.as_str())) {
        Ok(())
    } else {
        Err(err(format!(
            "instruction event/zone ({}, {}) is not admitted",
            ab.event, ab.active_zone
        )))
    }
}

/// Lower `put_card_from_hand` for controller's hand land placement even when the
/// enclosing spell/ability declares targets (e.g. `Broken Bond`).
///
/// Maps strictly to `Operation::SelectFromHand { instruction: HandSelection::PutLand | PutLandTapped }`,
/// which `effects/admission.rs` already admits without requiring empty `targets`.
/// Rejects non-land queries, non-controller players, `library_top` with targets,
/// extra/missing keys, `tapped: true` below V6, and schema versions below V5.
pub(super) fn lower_put_card_from_hand_targeted(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    _targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 5 {
        return Err(err("put_card_from_hand requires schema version 5+"));
    }
    let allowed = if ctx.schema_version >= 6 {
        &[
            ("resolve", "stack"),
            ("permanent.enter.self", "battlefield"),
            ("activate", "battlefield"),
            ("damage.dealt.self", "battlefield"),
            ("damage.dealt", "battlefield"),
            ("damage.received", "battlefield"),
        ][..]
    } else {
        &[("resolve", "stack")][..]
    };
    require_event_zone_in(ctx, allowed)?;
    if str_field(map, "destination").is_some() {
        return Err(err(
            "put_card_from_hand with `destination` requires no targets",
        ));
    }
    require_exact_keys(
        map,
        &["op", "player", "query", "tapped"],
        "put_card_from_hand",
    )?;
    let tapped = req_bool(map, "tapped", "put_card_from_hand")?;
    if tapped && ctx.schema_version < 6 {
        return Err(err(
            "put_card_from_hand with `tapped: true` requires schema version 6+",
        ));
    }
    let predicate = lower_object_predicate_ext(
        &map["query"],
        None,
        None,
        None,
        ctx.schema_version,
        false,
        false,
        false,
    )?;
    let hand_land = ObjectPredicate {
        zones: vec![Zone::Hand],
        types_all: vec![CardType::Land],
        ..ObjectPredicate::default()
    };
    if str_field(map, "player") != Some("$controller") || predicate != hand_land {
        return Err(err(
            "put_card_from_hand requires controller's hand land query",
        ));
    }
    Ok(Operation::SelectFromHand {
        instruction: if tapped {
            HandSelection::PutLandTapped
        } else {
            HandSelection::PutLand
        },
    })
}

/// Lower V6 `apply_if_public_condition` with `condition.kind == "kicked_cast"`
/// without requiring a preceding `bounce` on `$target.0` (e.g. `Protect the Negotiators`).
///
/// Maps strictly to `Operation::Conditional { condition: EffectCondition::PaidKicker, then_body, else_body: [] }`,
/// which `effects/admission.rs` (lines 1765-1776) already admits for V6+ spells declaring
/// `costs.kicker.is_some()` and a non-empty `then_body`.
pub(super) fn lower_kicked_conditional_general(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 6 {
        return Err(err(
            "general kicked conditional branch requires schema version 6+",
        ));
    }
    let ab = ctx
        .current_ability
        .ok_or_else(|| err("instruction lacks its checked source ability"))?;
    if ab.event != "resolve" || ab.active_zone != "stack" {
        return Err(err(
            "kicked conditional branch requires a resolving spell on the stack",
        ));
    }
    if targets.len() > 1 {
        return Err(err(
            "kicked conditional branch supports at most one spell target",
        ));
    }
    require_exact_keys(
        map,
        &[
            "op",
            "schema_version",
            "player",
            "cast_fact",
            "condition",
            "effects",
            "mechanic_ids",
            "prefix_mechanic_ids",
        ],
        "apply_if_public_condition",
    )?;
    if as_u16(&map["schema_version"]) != Some(2)
        || str_field(map, "player") != Some("$controller")
        || str_field(map, "cast_fact") != Some("$context.kicked")
    {
        return Err(err("conditional branch has invalid kicked-cast envelope"));
    }
    let cond = map["condition"]
        .as_object()
        .ok_or_else(|| err("conditional `condition` must be an object"))?;
    if str_field(cond, "kind") != Some("kicked_cast") || as_u16(&cond["schema_version"]) != Some(1)
    {
        return Err(err("only kicked_cast condition v1 is supported"));
    }
    require_exact_keys(cond, &["kind", "schema_version"], "kicked_cast condition")?;
    let has_kicker =
        super::costs::lower_spell_cost(ctx, ab)?.is_some_and(|cost| cost.kicker.is_some());
    if !has_kicker {
        return Err(err(
            "conditional branch references an undeclared kicker payment",
        ));
    }
    let children = map["effects"]
        .as_array()
        .ok_or_else(|| err("conditional `effects` must be an array"))?;
    if children.len() != 1 {
        return Err(err("kicked branch requires exactly one child instruction"));
    }
    let child_ctx = ctx.with_instruction_child(InstructionBranch::Then, 0);
    let child = super::instructions::lower_instruction_with_derivatives(
        &child_ctx,
        &children[0],
        &[],
        derivatives,
    )?;
    Ok(Operation::Conditional {
        condition: EffectCondition::PaidKicker,
        then_body: vec![child],
        else_body: Vec::new(),
    })
}

/// Lower V6 `choose_cards_apnap` whose single `players` entry is a closed
/// `target_owner_information` or `target_controller_information` v1 descriptor
/// bound to a permanent target at slot 0 (e.g. `Recoil`, `Assassin's Strike`).
///
/// Routes faithfully to `Operation::ChooseCardsApnap { selection }` with
/// `RecipientRef::TargetOwner { slot: 0 }` or `RecipientRef::TargetController { slot: 0 }`,
/// both already admitted by `effects/admission.rs` for permanent targets on V6+
/// and executed by `effects/private_selection.rs` / `effects/batch.rs`.
/// Fails closed for non-permanent targets (e.g. `Dismal Failure`), `$context.*`
/// entries (e.g. `Chilling Apparition`), wrong schema versions, extra keys, or
/// invalid `ApnapSelection` combinations.
pub(super) fn lower_choose_cards_apnap_target_info(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 6 {
        return Err(err(
            "choose_cards_apnap target information requires schema version 6+",
        ));
    }
    const ALLOWED_KEYS: &[&str] = &[
        "op",
        "actor",
        "players",
        "zone",
        "predicate",
        "count",
        "then",
        "hidden",
        "prompt",
        "target",
    ];
    for key in map.keys() {
        if !ALLOWED_KEYS.contains(&key.as_str()) {
            return Err(err(format!(
                "choose_cards_apnap has unsupported field `{key}`"
            )));
        }
    }
    if let Some(actor) = map.get("actor") {
        if actor.as_str() != Some("$controller") {
            return Err(err("choose_cards_apnap requires `$controller` actor"));
        }
    }
    if let Some(prompt) = map.get("prompt") {
        if prompt.as_str().is_none_or(|s| s.trim().is_empty()) {
            return Err(err(
                "choose_cards_apnap `prompt` must be a non-empty string",
            ));
        }
    }
    let players_arr = map
        .get("players")
        .and_then(Value::as_array)
        .ok_or_else(|| err("choose_cards_apnap has unsupported `players` selector"))?;
    if players_arr.len() != 1 {
        return Err(err("choose_cards_apnap has unsupported `players` selector"));
    }
    let players = if let Some(player_str) = players_arr[0].as_str() {
        if player_str == "$target.current_controller.0" {
            RecipientRef::TargetController { slot: 0 }
        } else {
            return Err(err("choose_cards_apnap has unsupported player entry"));
        }
    } else if let Some(player_obj) = players_arr[0].as_object() {
        require_exact_keys(
            player_obj,
            &["index", "kind", "schema_version"],
            "choose_cards_apnap player info",
        )?;
        if as_u16(&player_obj["schema_version"]) != Some(1)
            || as_u16(&player_obj["index"]) != Some(0)
        {
            return Err(err("choose_cards_apnap has unsupported player entry"));
        }
        match str_field(player_obj, "kind") {
            Some("target_owner_information") => RecipientRef::TargetOwner { slot: 0 },
            Some("target_controller_information") => RecipientRef::TargetController { slot: 0 },
            _ => return Err(err("choose_cards_apnap has unsupported player entry")),
        }
    } else {
        return Err(err("choose_cards_apnap has unsupported player entry"));
    };
    let target_ok = match players {
        RecipientRef::TargetController { slot: 0 } => {
            targets.len() == 1 && (is_permanent_target(&targets[0]) || is_stack_target(&targets[0]))
        }
        RecipientRef::TargetOwner { slot: 0 } => {
            targets.len() == 1 && is_permanent_target(&targets[0])
        }
        _ => false,
    };
    if !target_ok {
        return Err(err(
            "choose_cards_apnap target information requires exactly one compatible target",
        ));
    }
    if let Some(target_ref) = map.get("target") {
        if target_ref.as_str() != Some("$target.0") {
            return Err(err("choose_cards_apnap `target` must match `$target.0`"));
        }
    }
    let zone = match str_field(map, "zone") {
        Some("hand") => ApnapZone::Hand,
        Some("battlefield") => ApnapZone::Battlefield,
        Some("graveyard") => ApnapZone::Graveyard,
        Some("exile") => ApnapZone::Exile,
        other => {
            return Err(err(format!(
                "choose_cards_apnap has unsupported zone {other:?}"
            )));
        }
    };
    let action = match str_field(map, "then") {
        Some("discard") => ApnapAction::Discard,
        Some("sacrifice") => ApnapAction::Sacrifice,
        Some("exile") => ApnapAction::Exile,
        Some("return_to_hand" | "return_owner_hand") => ApnapAction::ReturnToHand,
        other => {
            return Err(err(format!(
                "choose_cards_apnap has unsupported action {other:?}"
            )));
        }
    };
    let count = map
        .get("count")
        .and_then(as_positive_u16)
        .ok_or_else(|| err("choose_cards_apnap `count` must be a positive u16"))?;
    let hidden = match map.get("hidden") {
        None => false,
        Some(v) => v
            .as_bool()
            .ok_or_else(|| err("choose_cards_apnap `hidden` must be a boolean"))?,
    };
    let predicate_val = map
        .get("predicate")
        .ok_or_else(|| err("choose_cards_apnap missing required field `predicate`"))?;
    let predicate = lower_object_predicate_ext(
        predicate_val,
        Some(&[zone.as_zone()]),
        None,
        None,
        ctx.schema_version,
        true,
        true,
        true,
    )?;
    let selection = ApnapSelection {
        players,
        zone,
        predicate,
        count,
        minimum: None,
        hidden,
        action,
    };
    selection
        .validate()
        .map_err(|_| err("choose_cards_apnap failed ApnapSelection::validate"))?;
    Ok(Operation::ChooseCardsApnap { selection })
}

/// Delegate `fixed_hand_inspection` strictly through `w8_hand_inspection::validate_fixed_hand_inspection`
/// (schema-v6 gated across all 3 key sets, 10 sub-shapes, and 20 predicate shapes) and then to
/// `w9_hand_inspection::lower_hand_inspection_opcode`.
///
/// Preserves the single authoritative fail-closed error contract with zero dropped
/// clauses and no duplicated opcode logic.
pub(super) fn lower_fixed_hand_inspection_delegate(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if str_field(map, "op") != Some(super::w9_hand_inspection::OP_FIXED_HAND_INSPECTION) {
        return Err(err("expected op `fixed_hand_inspection`"));
    }
    let _spec = super::w8_hand_inspection::validate_fixed_hand_inspection(
        map,
        ctx.schema_version,
        targets,
    )?;
    super::w9_hand_inspection::lower_hand_inspection_opcode(ctx, map, targets, derivatives)
}

/// Lower schema-v6 `discard_hands_then_draw` strictly via `w8_lib_impulsive::parse_discard_hands_then_draw`.
///
/// Only the strictly lossless whole-hand discard shape (`Standard { reduction: WheelReduction::None, offset: 0 }`)
/// maps to the existing `Operation::DiscardHands { players, random_count: None }` variant
/// (e.g. `Myojin of Night's Reach`). All other reductions (`own`, `greatest`), non-zero offsets,
/// prompted-count variants, and unsupported player selectors fail closed with zero dropped clauses.
pub(super) fn lower_discard_hands_then_draw_none(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    use super::w8_lib_impulsive::{
        DiscardHandsThenDrawSpec, WheelPlayers, WheelReduction, parse_discard_hands_then_draw,
    };

    let spec = parse_discard_hands_then_draw(map, ctx.schema_version)?;
    let (players_spec, reduction, offset) = match spec {
        DiscardHandsThenDrawSpec::Standard {
            players,
            reduction,
            offset,
            ..
        } => (players, reduction, offset),
        DiscardHandsThenDrawSpec::PromptedCount { .. } => {
            return Err(err(
                "discard_hands_then_draw prompted-count variant has no existing Operation representation",
            ));
        }
    };
    if reduction != WheelReduction::None || offset != 0 {
        return Err(err(format!(
            "discard_hands_then_draw (reduction={reduction:?}, offset={offset}) requires a wheel draw-with-count-capture Operation variant"
        )));
    }
    let players = match players_spec {
        WheelPlayers::Opponents if targets.is_empty() => RecipientRef::Opponents,
        WheelPlayers::All if targets.is_empty() => RecipientRef::AllPlayers,
        WheelPlayers::Explicit(refs)
            if targets.is_empty() && refs.len() == 1 && refs[0] == "$controller" =>
        {
            RecipientRef::Controller
        }
        WheelPlayers::Explicit(refs)
            if refs.len() == 1
                && refs[0] == "$target.0"
                && targets.len() == 1
                && matches!(
                    targets[0],
                    TargetRequirement::Player | TargetRequirement::OpponentPlayer
                ) =>
        {
            RecipientRef::AnnouncedTarget { slot: 0 }
        }
        other => {
            return Err(err(format!(
                "discard_hands_then_draw unsupported player selector/target combination: {other:?}, targets={targets:?}"
            )));
        }
    };
    Ok(Operation::DiscardHands {
        players,
        random_count: None,
    })
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::lowering::input::{AbilityIR, CardProgram, CardRecord};
    use serde_json::json;

    fn test_record() -> CardRecord {
        serde_json::from_value(json!({
            "oracle_id": "00000000-0000-0000-0000-000000000000",
            "name": "Test Spell",
            "layout": "normal",
            "mana_cost": "{1}{U}",
            "type_line": "Instant",
            "colors": ["U"],
            "color_identity": ["U"],
            "keywords": [],
            "faces": []
        }))
        .expect("valid CardRecord fixture")
    }

    fn test_program() -> CardProgram {
        serde_json::from_value(json!({
            "oracle_id": "00000000-0000-0000-0000-000000000000",
            "trust_level": "trusted",
            "requires_arbiter": false,
            "faces": [{
                "face_id": "front",
                "name": "Test Spell",
                "type_line": "Instant",
                "mana_cost": "{1}{U}"
            }],
            "abilities": [],
            "residuals": []
        }))
        .expect("valid CardProgram fixture")
    }

    fn spell_ability(_kicked: bool) -> AbilityIR {
        let val = json!({
            "key": "spell:front",
            "ability_id": "spell:front",
            "face_id": "front",
            "kind": "spell",
            "label": "Test Spell",
            "active_zone": "stack",
            "event": "resolve",
            "effects": [],
            "handlers": [],
            "capability_dependencies": [],
            "coverage": [],
            "provenance": { "face_id": "front" }
        });
        serde_json::from_value(val).expect("valid AbilityIR fixture")
    }

    fn kicker_cost_ability() -> AbilityIR {
        serde_json::from_value(json!({
            "key": "oid:static:front:n1",
            "ability_id": "static:front:n1",
            "face_id": "front",
            "event": "cast.cost",
            "active_zone": "all",
            "trust_level": "trusted",
            "effects": [],
            "capability_dependencies": ["casting.kicker.fixed_mana"],
            "handlers": [{
                "handler_id": "casting.kicker.fixed-mana.v1",
                "schema_version": 1,
                "event": "cast.cost",
                "requires_complete_card_program": true,
                "kicker": {
                    "schema_version": 1,
                    "ability_id": "ab1",
                    "line_index": 0,
                    "oracle_line": "Kicker {1}{R}",
                    "cost_text": "{1}{R}",
                    "mana_cost": {
                        "GENERIC": 1,
                        "W": 0,
                        "U": 0,
                        "B": 0,
                        "R": 1,
                        "G": 0,
                        "C": 0
                    }
                }
            }],
            "coverage": [],
            "provenance": { "face_id": "front" }
        }))
        .expect("valid kicker AbilityIR fixture")
    }

    fn obj(v: Value) -> Map<String, Value> {
        v.as_object().expect("json object").clone()
    }

    #[test]
    fn put_card_from_hand_targeted_accepts_land_and_rejects_adjacent() {
        let rec = test_record();
        let prog = test_program();
        let ab = spell_ability(false);
        let mut ctx = LoweringContext::new(&rec, &prog, 6);
        ctx.current_ability = Some(&ab);
        let targets = [TargetRequirement::Object {
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                types_any: vec![CardType::Artifact, CardType::Enchantment],
                ..ObjectPredicate::default()
            },
        }];
        let mut derivs = Vec::new();

        // Accept: Broken Bond shape (targeted spell + controller hand land).
        let land_query = json!({
            "colors_all": [],
            "colors_any": [],
            "controller": null,
            "exclude_ref": null,
            "excluded_types": [],
            "include_phased_out": false,
            "keywords_all": [],
            "known_to_actor": null,
            "owner": null,
            "subtypes_all": [],
            "supertypes_all": [],
            "tapped": null,
            "token": null,
            "types_all": ["land"],
            "types_any": [],
            "zones": ["hand"]
        });
        let op = lower_put_card_from_hand_targeted(
            &ctx,
            &obj(json!({
                "op": "put_card_from_hand",
                "player": "$controller",
                "query": land_query,
                "tapped": false
            })),
            &targets,
            &mut derivs,
        )
        .expect("targeted put land should lower");
        assert_eq!(
            op,
            Operation::SelectFromHand {
                instruction: HandSelection::PutLand,
            }
        );

        // Accept: tapped: true in V6.
        let op_tapped = lower_put_card_from_hand_targeted(
            &ctx,
            &obj(json!({
                "op": "put_card_from_hand",
                "player": "$controller",
                "query": land_query,
                "tapped": true
            })),
            &targets,
            &mut derivs,
        )
        .expect("targeted put land tapped should lower in V6");
        assert_eq!(
            op_tapped,
            Operation::SelectFromHand {
                instruction: HandSelection::PutLandTapped,
            }
        );

        // Reject: tapped: true in V5.
        let mut ctx_v5 = ctx;
        ctx_v5.schema_version = 5;
        assert!(
            lower_put_card_from_hand_targeted(
                &ctx_v5,
                &obj(json!({
                    "op": "put_card_from_hand",
                    "player": "$controller",
                    "query": land_query,
                    "tapped": true
                })),
                &targets,
                &mut derivs,
            )
            .is_err()
        );

        // Reject: non-land query (Stoneforge Mystic Equipment shape).
        let equip_query = json!({
            "colors_all": [],
            "colors_any": [],
            "controller": null,
            "exclude_ref": null,
            "excluded_types": [],
            "include_phased_out": false,
            "keywords_all": [],
            "known_to_actor": null,
            "owner": null,
            "subtypes_all": ["equipment"],
            "supertypes_all": [],
            "tapped": null,
            "token": null,
            "types_all": ["artifact"],
            "types_any": [],
            "zones": ["hand"]
        });
        assert!(
            lower_put_card_from_hand_targeted(
                &ctx,
                &obj(json!({
                    "op": "put_card_from_hand",
                    "player": "$controller",
                    "query": equip_query,
                    "tapped": false
                })),
                &targets,
                &mut derivs,
            )
            .is_err()
        );

        // Reject: library_top with targets.
        assert!(
            lower_put_card_from_hand_targeted(
                &ctx,
                &obj(json!({
                    "op": "put_card_from_hand",
                    "player": "$controller",
                    "destination": "library_top",
                    "count": 1
                })),
                &targets,
                &mut derivs,
            )
            .is_err()
        );

        // Reject: extra key.
        assert!(
            lower_put_card_from_hand_targeted(
                &ctx,
                &obj(json!({
                    "op": "put_card_from_hand",
                    "player": "$controller",
                    "query": land_query,
                    "tapped": false,
                    "extra": true
                })),
                &targets,
                &mut derivs,
            )
            .is_err()
        );

        // Accept: damage triggers on battlefield in V6 (damage.dealt.self, damage.dealt, damage.received).
        for event in ["damage.dealt.self", "damage.dealt", "damage.received"] {
            let mut dmg_ab = spell_ability(false);
            dmg_ab.event = event.to_string();
            dmg_ab.active_zone = "battlefield".to_string();
            let mut dmg_ctx = LoweringContext::new(&rec, &prog, 6);
            dmg_ctx.current_ability = Some(&dmg_ab);
            let op = lower_put_card_from_hand_targeted(
                &dmg_ctx,
                &obj(json!({
                    "op": "put_card_from_hand",
                    "player": "$controller",
                    "query": land_query,
                    "tapped": false
                })),
                &[],
                &mut derivs,
            )
            .expect("V6 battlefield damage trigger should lower put_card_from_hand");
            assert_eq!(
                op,
                Operation::SelectFromHand {
                    instruction: HandSelection::PutLand,
                }
            );

            // Reject in V5.
            dmg_ctx.schema_version = 5;
            assert!(
                lower_put_card_from_hand_targeted(
                    &dmg_ctx,
                    &obj(json!({
                        "op": "put_card_from_hand",
                        "player": "$controller",
                        "query": land_query,
                        "tapped": false
                    })),
                    &[],
                    &mut derivs,
                )
                .is_err()
            );

            // Reject off battlefield in V6.
            dmg_ctx.schema_version = 6;
            let mut dmg_ab_gy = dmg_ab.clone();
            dmg_ab_gy.active_zone = "graveyard".to_string();
            dmg_ctx.current_ability = Some(&dmg_ab_gy);
            assert!(
                lower_put_card_from_hand_targeted(
                    &dmg_ctx,
                    &obj(json!({
                        "op": "put_card_from_hand",
                        "player": "$controller",
                        "query": land_query,
                        "tapped": false
                    })),
                    &[],
                    &mut derivs,
                )
                .is_err()
            );
        }
    }

    #[test]
    fn kicked_conditional_general_accepts_and_rejects_adjacent() {
        let rec = test_record();
        let mut prog = test_program();
        prog.abilities.push(spell_ability(true));
        prog.abilities.push(kicker_cost_ability());
        let ctx = LoweringContext::new(&rec, &prog, 6)
            .for_ability(&prog.abilities[0])
            .expect("verified source face")
            .for_instruction(0);
        let targets = [TargetRequirement::Object {
            predicate: ObjectPredicate {
                zones: vec![Zone::Stack],
                ..ObjectPredicate::default()
            },
        }];
        let mut derivs = Vec::new();

        // Accept: kicked branch at index 0 (no preceding bounce required).
        let op = lower_kicked_conditional_general(
            &ctx,
            &obj(json!({
                "op": "apply_if_public_condition",
                "schema_version": 2,
                "player": "$controller",
                "cast_fact": "$context.kicked",
                "condition": { "kind": "kicked_cast", "schema_version": 1 },
                "effects": [{ "op": "draw", "player": "$controller", "count": 1, "private": true }],
                "mechanic_ids": ["cr-121-drawing-a-card"],
                "prefix_mechanic_ids": []
            })),
            &targets,
            &mut derivs,
        )
        .expect("V6 kicked conditional should lower without preceding bounce");
        assert_eq!(
            op,
            Operation::Conditional {
                condition: EffectCondition::PaidKicker,
                then_body: vec![Operation::Draw { amount: 1 }],
                else_body: Vec::new(),
            }
        );

        // Reject: schema version 5.
        let mut ctx_v5 = ctx;
        ctx_v5.schema_version = 5;
        assert!(lower_kicked_conditional_general(
            &ctx_v5,
            &obj(json!({
                "op": "apply_if_public_condition",
                "schema_version": 2,
                "player": "$controller",
                "cast_fact": "$context.kicked",
                "condition": { "kind": "kicked_cast", "schema_version": 1 },
                "effects": [{ "op": "draw", "player": "$controller", "count": 1, "private": true }],
                "mechanic_ids": [],
                "prefix_mechanic_ids": []
            })),
            &targets,
            &mut derivs,
        )
        .is_err());

        // Reject: spell without declared kicker.
        let mut prog_no_kicker = test_program();
        prog_no_kicker.abilities.push(spell_ability(false));
        let ctx_no_kicker = LoweringContext::new(&rec, &prog_no_kicker, 6)
            .for_ability(&prog_no_kicker.abilities[0])
            .expect("verified source face")
            .for_instruction(0);
        assert!(lower_kicked_conditional_general(
            &ctx_no_kicker,
            &obj(json!({
                "op": "apply_if_public_condition",
                "schema_version": 2,
                "player": "$controller",
                "cast_fact": "$context.kicked",
                "condition": { "kind": "kicked_cast", "schema_version": 1 },
                "effects": [{ "op": "draw", "player": "$controller", "count": 1, "private": true }],
                "mechanic_ids": [],
                "prefix_mechanic_ids": []
            })),
            &targets,
            &mut derivs,
        )
        .is_err());

        // Reject: extra key in condition or multiple children.
        assert!(lower_kicked_conditional_general(
            &ctx,
            &obj(json!({
                "op": "apply_if_public_condition",
                "schema_version": 2,
                "player": "$controller",
                "cast_fact": "$context.kicked",
                "condition": { "kind": "kicked_cast", "schema_version": 1, "extra": 1 },
                "effects": [{ "op": "draw", "player": "$controller", "count": 1, "private": true }],
                "mechanic_ids": [],
                "prefix_mechanic_ids": []
            })),
            &targets,
            &mut derivs,
        )
        .is_err());
        assert!(
            lower_kicked_conditional_general(
                &ctx,
                &obj(json!({
                    "op": "apply_if_public_condition",
                    "schema_version": 2,
                    "player": "$controller",
                    "cast_fact": "$context.kicked",
                    "condition": { "kind": "kicked_cast", "schema_version": 1 },
                    "effects": [
                        { "op": "draw", "player": "$controller", "count": 1, "private": true },
                        { "op": "draw", "player": "$controller", "count": 1, "private": true }
                    ],
                    "mechanic_ids": [],
                    "prefix_mechanic_ids": []
                })),
                &targets,
                &mut derivs,
            )
            .is_err()
        );
    }

    #[test]
    fn choose_cards_apnap_target_info_accepts_owner_and_controller_and_rejects_adjacent() {
        let rec = test_record();
        let prog = test_program();
        let ab = spell_ability(false);
        let mut ctx = LoweringContext::new(&rec, &prog, 6);
        ctx.current_ability = Some(&ab);
        let perm_targets = [TargetRequirement::Object {
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                ..ObjectPredicate::default()
            },
        }];
        let creature_targets = [TargetRequirement::Creature];
        let stack_targets = [TargetRequirement::Object {
            predicate: ObjectPredicate {
                zones: vec![Zone::Stack],
                ..ObjectPredicate::default()
            },
        }];
        let hand_query = json!({
            "colors_all": [],
            "colors_any": [],
            "controller": null,
            "exclude_ref": null,
            "excluded_types": [],
            "include_phased_out": false,
            "keywords_all": [],
            "known_to_actor": null,
            "owner": null,
            "subtypes_all": [],
            "supertypes_all": [],
            "tapped": null,
            "token": null,
            "types_all": [],
            "types_any": [],
            "zones": ["hand"]
        });
        let mut derivs = Vec::new();

        // Accept: Recoil shape (`target_owner_information`).
        let recoil = lower_choose_cards_apnap_target_info(
            &ctx,
            &obj(json!({
                "op": "choose_cards_apnap",
                "actor": "$controller",
                "players": [{ "index": 0, "kind": "target_owner_information", "schema_version": 1 }],
                "zone": "hand",
                "predicate": hand_query,
                "count": 1,
                "hidden": true,
                "prompt": "Choose the required card(s) to discard.",
                "then": "discard"
            })),
            &perm_targets,
            &mut derivs,
        )
        .expect("Recoil target_owner_information should lower");
        assert_eq!(
            recoil,
            Operation::ChooseCardsApnap {
                selection: ApnapSelection {
                    players: RecipientRef::TargetOwner { slot: 0 },
                    zone: ApnapZone::Hand,
                    predicate: ObjectPredicate {
                        zones: vec![Zone::Hand],
                        ..ObjectPredicate::default()
                    },
                    count: 1,
                    minimum: None,
                    hidden: true,
                    action: ApnapAction::Discard,
                },
            }
        );

        // Accept: Assassin's Strike shape (`target_controller_information`).
        let strike = lower_choose_cards_apnap_target_info(
            &ctx,
            &obj(json!({
                "op": "choose_cards_apnap",
                "actor": "$controller",
                "players": [{ "index": 0, "kind": "target_controller_information", "schema_version": 1 }],
                "zone": "hand",
                "predicate": hand_query,
                "count": 1,
                "hidden": true,
                "prompt": "Choose the required card(s) to discard.",
                "then": "discard"
            })),
            &creature_targets,
            &mut derivs,
        )
        .expect("Assassin's Strike target_controller_information should lower");
        assert_eq!(
            strike,
            Operation::ChooseCardsApnap {
                selection: ApnapSelection {
                    players: RecipientRef::TargetController { slot: 0 },
                    zone: ApnapZone::Hand,
                    predicate: ObjectPredicate {
                        zones: vec![Zone::Hand],
                        ..ObjectPredicate::default()
                    },
                    count: 1,
                    minimum: None,
                    hidden: true,
                    action: ApnapAction::Discard,
                },
            }
        );

        // Reject: schema version 5.
        let mut ctx_v5 = ctx;
        ctx_v5.schema_version = 5;
        assert!(lower_choose_cards_apnap_target_info(
            &ctx_v5,
            &obj(json!({
                "op": "choose_cards_apnap",
                "actor": "$controller",
                "players": [{ "index": 0, "kind": "target_owner_information", "schema_version": 1 }],
                "zone": "hand",
                "predicate": hand_query,
                "count": 1,
                "hidden": true,
                "then": "discard"
            })),
            &perm_targets,
            &mut derivs,
        )
        .is_err());

        // Accept: Dismal Failure shape (`$target.current_controller.0` on StackSpell).
        let stack_spell_targets = [TargetRequirement::StackSpell {
            exclude_self: true,
            predicate: None,
        }];
        let dismal = lower_choose_cards_apnap_target_info(
            &ctx,
            &obj(json!({
                "op": "choose_cards_apnap",
                "actor": "$controller",
                "players": ["$target.current_controller.0"],
                "zone": "hand",
                "predicate": hand_query,
                "count": 1,
                "hidden": true,
                "prompt": "Choose the required card(s) to discard.",
                "then": "discard"
            })),
            &stack_spell_targets,
            &mut derivs,
        )
        .expect("Dismal Failure stack-spell target controller should lower");
        assert_eq!(
            dismal,
            Operation::ChooseCardsApnap {
                selection: ApnapSelection {
                    players: RecipientRef::TargetController { slot: 0 },
                    zone: ApnapZone::Hand,
                    predicate: ObjectPredicate {
                        zones: vec![Zone::Hand],
                        ..ObjectPredicate::default()
                    },
                    count: 1,
                    minimum: None,
                    hidden: true,
                    action: ApnapAction::Discard,
                },
            }
        );

        // Accept: `target_controller_information` v1 on StackSpell.
        let stack_ctrl_info = lower_choose_cards_apnap_target_info(
            &ctx,
            &obj(json!({
                "op": "choose_cards_apnap",
                "actor": "$controller",
                "players": [{ "index": 0, "kind": "target_controller_information", "schema_version": 1 }],
                "zone": "hand",
                "predicate": hand_query,
                "count": 1,
                "hidden": true,
                "then": "discard"
            })),
            &stack_spell_targets,
            &mut derivs,
        )
        .expect("target_controller_information on StackSpell should lower");
        assert_eq!(stack_ctrl_info, dismal);

        // Reject: `target_owner_information` v1 on StackSpell (admission only admits permanent targets).
        assert!(lower_choose_cards_apnap_target_info(
            &ctx,
            &obj(json!({
                "op": "choose_cards_apnap",
                "actor": "$controller",
                "players": [{ "index": 0, "kind": "target_owner_information", "schema_version": 1 }],
                "zone": "hand",
                "predicate": hand_query,
                "count": 1,
                "hidden": true,
                "then": "discard"
            })),
            &stack_spell_targets,
            &mut derivs,
        )
        .is_err());

        // Reject: untyped raw `TargetRequirement::Object { zones: [Stack] }`.
        assert!(lower_choose_cards_apnap_target_info(
            &ctx,
            &obj(json!({
                "op": "choose_cards_apnap",
                "actor": "$controller",
                "players": [{ "index": 0, "kind": "target_controller_information", "schema_version": 1 }],
                "zone": "hand",
                "predicate": hand_query,
                "count": 1,
                "hidden": true,
                "then": "discard"
            })),
            &stack_targets,
            &mut derivs,
        )
        .is_err());

        // Reject: `$context.target` (Chilling Apparition shape).
        assert!(
            lower_choose_cards_apnap_target_info(
                &ctx,
                &obj(json!({
                    "op": "choose_cards_apnap",
                    "actor": "$controller",
                    "players": ["$context.target"],
                    "zone": "hand",
                    "predicate": hand_query,
                    "count": 1,
                    "hidden": true,
                    "then": "discard"
                })),
                &[],
                &mut derivs,
            )
            .is_err()
        );

        // Reject: wrong index or schema_version in player descriptor.
        assert!(lower_choose_cards_apnap_target_info(
            &ctx,
            &obj(json!({
                "op": "choose_cards_apnap",
                "actor": "$controller",
                "players": [{ "index": 1, "kind": "target_owner_information", "schema_version": 1 }],
                "zone": "hand",
                "predicate": hand_query,
                "count": 1,
                "hidden": true,
                "then": "discard"
            })),
            &perm_targets,
            &mut derivs,
        )
        .is_err());
    }

    #[test]
    fn fixed_hand_inspection_validates_w8_and_delegates_fail_closed_to_w9() {
        let rec = test_record();
        let prog = test_program();
        let ab = spell_ability(false);
        let mut ctx = LoweringContext::new(&rec, &prog, 6);
        ctx.current_ability = Some(&ab);
        let opp_target = [TargetRequirement::OpponentPlayer];
        let mut derivs = Vec::new();
        let nonland_predicate = json!({
            "excluded_supertypes": [],
            "mana_value_max": null,
            "mana_value_min": null,
            "query": {
                "colors_all": [],
                "colors_any": [],
                "controller": null,
                "exclude_ref": null,
                "excluded_types": ["land"],
                "include_phased_out": false,
                "keywords_all": [],
                "known_to_actor": null,
                "owner": null,
                "subtypes_all": [],
                "supertypes_all": [],
                "tapped": null,
                "token": null,
                "types_all": [],
                "types_any": [],
                "zones": ["hand"]
            }
        });

        // Valid Gix's Caress shape passes w8_hand_inspection and fails closed via w9.
        let gix_err = lower_fixed_hand_inspection_delegate(
            &ctx,
            &obj(json!({
                "op": "fixed_hand_inspection",
                "action": "discard",
                "inspection": "reveal",
                "player": "$controller",
                "target": "$target.0",
                "predicate": nonland_predicate.clone()
            })),
            &opp_target,
            &mut derivs,
        )
        .expect("fixed_hand_inspection must lower to Operation::InspectHandAndAct");
        assert!(matches!(
            gix_err,
            Operation::InspectHandAndAct { .. }
        ));

        // Invalid Gix's Caress shape (`predicate: null` on `discard`) is rejected by w8 validator.
        let gix_null_err = lower_fixed_hand_inspection_delegate(
            &ctx,
            &obj(json!({
                "op": "fixed_hand_inspection",
                "action": "discard",
                "inspection": "reveal",
                "player": "$controller",
                "target": "$target.0",
                "predicate": null
            })),
            &opp_target,
            &mut derivs,
        )
        .expect_err("discard with null predicate must be rejected");
        assert!(format!("{gix_null_err:?}").contains("requires a non-null `predicate`"));

        // Valid Thoughtcutter Agent shape passes w8_hand_inspection and lowers via w9.
        let agent_err = lower_fixed_hand_inspection_delegate(
            &ctx,
            &obj(json!({
                "op": "fixed_hand_inspection",
                "action": "observe",
                "inspection": "reveal",
                "player": "$controller",
                "target": "$target.0",
                "predicate": null
            })),
            &[TargetRequirement::Player],
            &mut derivs,
        )
        .expect("Thoughtcutter Agent observe must lower");
        assert!(matches!(
            agent_err,
            Operation::InspectHandAndAct { .. }
        ));

        // Valid Port Inspector defending-player observation lowers via w9.
        let port_err = lower_fixed_hand_inspection_delegate(
            &ctx,
            &obj(json!({
                "op": "fixed_hand_inspection",
                "action": "observe",
                "inspection": "look",
                "player": "$controller",
                "target": "$context.defending_player",
                "predicate": null,
                "defending_hand_observation_version": 1
            })),
            &[],
            &mut derivs,
        )
        .expect("Port Inspector must lower");
        assert!(matches!(
            port_err,
            Operation::InspectHandAndAct { .. }
        ));

        // Valid Elite Spellbinder play-tax shape lowers via w9.
        let tax_err = lower_fixed_hand_inspection_delegate(
            &ctx,
            &obj(json!({
                "op": "fixed_hand_inspection",
                "action": "exile",
                "inspection": "look",
                "player": "$controller",
                "target": "$target.0",
                "predicate": nonland_predicate,
                "optional_owner_play_tax": 2
            })),
            &opp_target,
            &mut derivs,
        )
        .expect("Elite Spellbinder must lower");
        assert!(matches!(
            tax_err,
            Operation::InspectHandAndAct { .. }
        ));

        // Reject schema version < 6.
        let mut ctx_v5 = ctx;
        ctx_v5.schema_version = 5;
        let v5_err = lower_fixed_hand_inspection_delegate(
            &ctx_v5,
            &obj(json!({
                "op": "fixed_hand_inspection",
                "action": "observe",
                "inspection": "reveal",
                "player": "$controller",
                "target": "$target.0",
                "predicate": null
            })),
            &[TargetRequirement::Player],
            &mut derivs,
        )
        .expect_err("fixed_hand_inspection must reject schema version < 6");
        assert!(format!("{v5_err:?}").contains("schema version 6+"));

        // Reject wrong opcode.
        assert!(
            lower_fixed_hand_inspection_delegate(
                &ctx,
                &obj(json!({ "op": "draw" })),
                &opp_target,
                &mut derivs,
            )
            .is_err()
        );
    }

    #[test]
    fn discard_hands_then_draw_none_lowers_lossless_and_rejects_adjacent() {
        let rec = test_record();
        let prog = test_program();
        let ab = spell_ability(false);
        let mut ctx = LoweringContext::new(&rec, &prog, 6);
        ctx.current_ability = Some(&ab);
        let mut derivs = Vec::new();

        // Accept: Myojin of Night's Reach (`players: "opponents", reduction: "none", offset: 0`).
        let myojin = lower_discard_hands_then_draw_none(
            &ctx,
            &obj(json!({
                "op": "discard_hands_then_draw",
                "actor": "$controller",
                "players": "opponents",
                "reduction": "none",
                "offset": 0,
                "schema_version": 7
            })),
            &[],
            &mut derivs,
        )
        .expect("Myojin lossless DiscardHands should lower");
        assert_eq!(
            myojin,
            Operation::DiscardHands {
                players: RecipientRef::Opponents,
                random_count: None,
            }
        );

        // Accept: targeted `$target.0` with `Player | OpponentPlayer`.
        let targeted = lower_discard_hands_then_draw_none(
            &ctx,
            &obj(json!({
                "op": "discard_hands_then_draw",
                "actor": "$controller",
                "players": ["$target.0"],
                "reduction": "none",
                "offset": 0,
                "schema_version": 7
            })),
            &[TargetRequirement::OpponentPlayer],
            &mut derivs,
        )
        .expect("targeted lossless DiscardHands should lower");
        assert_eq!(
            targeted,
            Operation::DiscardHands {
                players: RecipientRef::AnnouncedTarget { slot: 0 },
                random_count: None,
            }
        );

        // Reject: schema version < 6.
        let mut ctx_v5 = ctx;
        ctx_v5.schema_version = 5;
        assert!(
            lower_discard_hands_then_draw_none(
                &ctx_v5,
                &obj(json!({
                    "op": "discard_hands_then_draw",
                    "actor": "$controller",
                    "players": "opponents",
                    "reduction": "none",
                    "offset": 0,
                    "schema_version": 7
                })),
                &[],
                &mut derivs,
            )
            .is_err()
        );

        // Reject: non-none reduction (Windfall / Heartwarming Redemption).
        assert!(
            lower_discard_hands_then_draw_none(
                &ctx,
                &obj(json!({
                    "op": "discard_hands_then_draw",
                    "actor": "$controller",
                    "players": "all",
                    "reduction": "greatest",
                    "offset": 0,
                    "schema_version": 1
                })),
                &[],
                &mut derivs,
            )
            .is_err()
        );

        // Reject: non-zero offset.
        assert!(
            lower_discard_hands_then_draw_none(
                &ctx,
                &obj(json!({
                    "op": "discard_hands_then_draw",
                    "actor": "$controller",
                    "players": "opponents",
                    "reduction": "none",
                    "offset": 1,
                    "schema_version": 7
                })),
                &[],
                &mut derivs,
            )
            .is_err()
        );

        // Reject: prompted count variant (Occult Epiphany).
        assert!(lower_discard_hands_then_draw_none(
            &ctx,
            &obj(json!({
                "op": "discard_hands_then_draw",
                "actor": "$controller",
                "players": ["$controller"],
                "count": { "kind": "cast_x_effect_amount", "coefficient": 1, "schema_version": 1 },
                "prompt": "Choose cards to discard.",
                "schema_version": 10
            })),
            &[],
            &mut derivs,
        )
        .is_err());

        // Reject: targeted `$target.0` with missing target requirement.
        assert!(
            lower_discard_hands_then_draw_none(
                &ctx,
                &obj(json!({
                    "op": "discard_hands_then_draw",
                    "actor": "$controller",
                    "players": ["$target.0"],
                    "reduction": "none",
                    "offset": 0,
                    "schema_version": 7
                })),
                &[],
                &mut derivs,
            )
            .is_err()
        );
    }

    #[test]
    fn wave5_library_and_impulse_opcodes_gate_v6_and_fail_closed_on_ast_gaps() {
        use crate::lowering::w9_scry_surveil_mill as w9;

        let rec = test_record();
        let prog = test_program();
        let ab = spell_ability(false);
        let mut ctx_v6 = LoweringContext::new(&rec, &prog, 6);
        ctx_v6.current_ability = Some(&ab);
        let mut ctx_v5 = LoweringContext::new(&rec, &prog, 5);
        ctx_v5.current_ability = Some(&ab);
        let mut derivs = Vec::new();

        // 1. variable_library_selection (Worldly Counsel base shape).
        let var_sel = obj(json!({
            "op": "variable_library_selection",
            "schema_version": 1,
            "player": "$controller",
            "look_count": {
                "kind": "cast_x_effect_amount",
                "coefficient": 1,
                "schema_version": 1
            },
            "minimum": 0,
            "maximum": 2,
            "predicate_groups": [],
            "public_reveal": false,
            "selected_reveal": false,
            "selection_policy": "up_to_any",
            "remainder_destination": "library_bottom",
            "remainder_order": "random"
        }));
        assert!(w9::lower_variable_library_selection(&ctx_v5, &var_sel, &[], &mut derivs).is_err());
        let err = w9::lower_variable_library_selection(&ctx_v6, &var_sel, &[], &mut derivs)
            .expect_err("variable_library_selection must fail closed on fixed u16 look count");
        assert!(format!("{err:?}").contains("fixed u16 look counts"));

        // 2. exile_fixed_library_tops_and_cast (Party Thrasher chosen-impulse shape).
        let exile_tops = obj(json!({
            "op": "exile_fixed_library_tops_and_cast",
            "schema_version": 2,
            "player": "$controller",
            "scope": "controller_chosen_impulse",
            "count": 2,
            "duration": "until_end_of_turn"
        }));
        assert!(
            w9::lower_exile_fixed_library_tops_and_cast(&ctx_v5, &exile_tops, &[], &mut derivs)
                .is_err()
        );
        let err =
            w9::lower_exile_fixed_library_tops_and_cast(&ctx_v6, &exile_tops, &[], &mut derivs)
                .expect_err("chosen impulse must fail closed on ExileTopAndPermit");
        assert!(format!("{err:?}").contains("controller_chosen_impulse"));

        // 3. reveal_until_library_selection (Standard matching shape).
        let reveal_until = obj(json!({
            "op": "reveal_until_library_selection",
            "schema_version": 1,
            "player": "$controller",
            "predicate_groups": [[{"types_any": ["land"]}]],
            "selection": "matching",
            "stop_count": 1,
            "selected_destination": "hand",
            "entry_tapped": false,
            "remainder_destination": "library_bottom",
            "remainder_order": "random"
        }));
        assert!(w9::lower_reveal_until(&ctx_v5, &reveal_until, &[], &mut derivs).is_err());
        let err = w9::lower_reveal_until(&ctx_v6, &reveal_until, &[], &mut derivs)
            .expect_err("reveal_until_library_selection must fail closed on missing RevealUntil");
        assert!(format!("{err:?}").contains("LibrarySelection::RevealUntil"));

        // 4. choose_owner_library_position (canonical single corpus shape).
        let choose_pos = obj(json!({
            "op": "choose_owner_library_position",
            "schema_version": 1,
            "card": "$target.0",
            "player": {
                "schema_version": 1,
                "kind": "target_owner_information",
                "index": 0
            }
        }));
        assert!(
            w9::lower_choose_owner_library_position(&ctx_v5, &choose_pos, &[], &mut derivs)
                .is_err()
        );
        let err = w9::lower_choose_owner_library_position(&ctx_v6, &choose_pos, &[], &mut derivs)
            .expect_err("choose_owner_library_position must fail closed on fixed LibraryPosition");
        assert!(format!("{err:?}").contains("fixed LibraryPosition"));

        // 5. exile_top_library_card (plain controller & ingest shapes).
        let exile_top = obj(json!({
            "op": "exile_top_library_card",
            "player": "$context.target"
        }));
        let err = w9::lower_exile_top(&ctx_v6, &exile_top, &[], &mut derivs)
            .expect_err("exile_top_library_card must fail closed on missing ExileTop");
        assert!(format!("{err:?}").contains("LibraryInstruction::ExileTop"));
        let err_v5 = w9::lower_exile_top(&ctx_v5, &exile_top, &[], &mut derivs)
            .expect_err("exile_top_library_card must fail closed in v5");
        assert!(format!("{err_v5:?}").contains("LibraryInstruction::ExileTop"));
    }
}
