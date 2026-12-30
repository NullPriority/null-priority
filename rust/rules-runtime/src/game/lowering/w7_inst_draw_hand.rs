// W7_HOOKLIST:
//   lowering/mod.rs:
//     mod w7_inst_draw_hand;
//   lowering/instructions.rs (OPCODE_TABLE / fallback delegation):
//     ("put_card_from_hand", ...) -> fallback to super::w7_inst_draw_hand::lower_put_card_from_hand_targeted
//       when lower_put_card_from_hand returns Err and targets is non-empty (closes Broken Bond, dist=2, solo=2)
//     ("apply_if_public_condition", ...) -> fallback to super::w7_inst_draw_hand::lower_kicked_conditional_general
//       when lower_conditional fails the preceding-bounce check on kicked_cast v1 (closes Protect the Negotiators, dist=2, solo=2)
//   NOTE: Do NOT wire the 31 verified_fail_closed items; they require missing Operation /
//   HandSelection / ApnapSelection / RecipientRef / OptionalPaymentCost / InterveningCondition
//   or effects/admission.rs variants documented below.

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

use serde_json::{Map, Value};

use crate::game::artifacts::action_targets::TargetRequirement;
use crate::game::artifacts::instruction::Operation;
use crate::game::artifacts::instruction_path::{EffectCondition, InstructionBranch};
use crate::game::artifacts::private_selection::HandSelection;
use crate::game::artifacts::{CardType, ObjectPredicate, TokenDefinition};
use crate::game::state::Zone;

use super::context::{LoweringContext, LoweringError, LoweringResult};
use super::predicates::lower_object_predicate_ext;

fn err(message: impl Into<String>) -> LoweringError {
    LoweringError::native(message)
}

fn require_exact_keys(
    map: &Map<String, Value>,
    expected: &[&str],
    label: &str,
) -> LoweringResult<()> {
    for key in map.keys() {
        if !expected.contains(&key.as_str()) {
            return Err(err(format!("unexpected key `{key}` in {label}")));
        }
    }
    for key in expected {
        if !map.contains_key(*key) {
            return Err(err(format!("missing required key `{key}` in {label}")));
        }
    }
    Ok(())
}

fn str_field<'a>(map: &'a Map<String, Value>, key: &str) -> Option<&'a str> {
    map.get(key).and_then(Value::as_str)
}

fn req_bool(map: &Map<String, Value>, key: &str, label: &str) -> LoweringResult<bool> {
    map.get(key)
        .ok_or_else(|| err(format!("{label} missing required field `{key}`")))?
        .as_bool()
        .ok_or_else(|| err(format!("{label}.{key} must be a boolean")))
}

fn as_u16(val: &Value) -> Option<u16> {
    val.as_u64().and_then(|n| u16::try_from(n).ok())
}

fn require_event_zone_in(ctx: &LoweringContext<'_>, allowed: &[(&str, &str)]) -> LoweringResult<()> {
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
    require_exact_keys(map, &["op", "player", "query", "tapped"], "put_card_from_hand")?;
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
    if str_field(cond, "kind") != Some("kicked_cast") || as_u16(&cond["schema_version"]) != Some(1) {
        return Err(err("only kicked_cast condition v1 is supported"));
    }
    require_exact_keys(cond, &["kind", "schema_version"], "kicked_cast condition")?;
    let has_kicker = super::costs::lower_spell_cost(ctx, ab)?
        .is_some_and(|cost| cost.kicker.is_some());
    if !has_kicker {
        return Err(err(
            "conditional branch references an undeclared kicker payment",
        ));
    }
    let children = map["effects"]
        .as_array()
        .ok_or_else(|| err("conditional `effects` must be an array"))?;
    if children.len() != 1 {
        return Err(err(
            "kicked branch requires exactly one child instruction",
        ));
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

#[cfg(test)]
mod tests {
    use super::*;
    use crate::game::lowering::input::{AbilityIR, CardProgram, CardRecord};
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
        assert!(lower_put_card_from_hand_targeted(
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
        .is_err());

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
        assert!(lower_put_card_from_hand_targeted(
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
        .is_err());

        // Reject: library_top with targets.
        assert!(lower_put_card_from_hand_targeted(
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
        .is_err());

        // Reject: extra key.
        assert!(lower_put_card_from_hand_targeted(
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
        .is_err());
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
        assert!(lower_kicked_conditional_general(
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
        .is_err());
    }
}
