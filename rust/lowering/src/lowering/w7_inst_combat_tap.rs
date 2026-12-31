//! Wave 7M standalone lowering submodule for combat and tap/untap instructions.
//!
//! Covers all 25 items (`dist=329`) in `w7_mega/w7_inst_combat_tap.json` without
//! modifying `lowering/mod.rs` or `lowering/instructions.rs`.
//!
//! // W7_HOOKLIST:
//! // 1. Add module declaration in `lowering/mod.rs`:
//! //    mod w7_inst_combat_tap;
//! // 2. Add `OPCODE_TABLE` entries in `lowering/instructions.rs`:
//! //    ("tap_targets", super::w7_inst_combat_tap::lower_tap_targets),
//! //    ("choose_untap_lands", super::w7_inst_combat_tap::lower_choose_untap_lands),
//! //    ("opponent_choose_lone_blocker", super::w7_inst_combat_tap::lower_opponent_choose_lone_blocker),
//! //    ("temporary_protected_attack_payment", super::w7_inst_combat_tap::lower_temporary_protected_attack_payment),
//! // 3. Optional replacement / delegation hooks in `lowering/instructions.rs`:
//! //    - `("tap", super::w7_inst_combat_tap::lower_tap_ext)` (preserves `$target.0` -> `Operation::TapTarget`,
//! //      emits exact missing-variant diagnostics for `source_attachment`, `$source.zone_object`,
//! //      `$event.damaged_permanent`, `$event.block_counterpart`, `tap_enchanted_unattach_equipment`)
//! //    - `choose_option` dispatch: delegate `reselect_attack_batch` -> `lower_reselect_attack_batch`,
//! //      `attacking_card_entry` -> `lower_attacking_card_entry`
//! //    - `prohibit_next_untap` dispatch: delegate `scope: "lands"` -> `lower_prohibit_next_untap_player_scope`
//! // 4. Already wired in `lowering/instructions.rs` (verified key-for-key against corpus):
//! //    - line 124: ("untap_targets", super::w9_combat_extra::lower_untap_targets)  [Zephyr Winder, dist=18]
//! //    - line 226: ("goad", super::w9_combat_extra::lower_goad)                    [Bothersome Quasit, dist=20]
//! //    - line 228: ("detain_permanents", super::w9_combat_extra::lower_detain)     [Lyev Skyknight, dist=11]
//! //    - line 230: ("suspect_permanent", super::w9_combat_extra::lower_suspect)    [Convenient Target*, dist=8]
//! //      (*plain `$target.0`/`$targets` closed; `source_attachment`/`$source.zone_object`/`clear` stay fail-closed)
//! // 5. Audited fail-closed outside `instructions.rs` (new artifact/schema variants required):
//! //    - `combat_restrictions.rs:1305` Red Cliffs Armada (dist=30): needs `DeclarationRestriction::CantAttackUnlessDefendingPlayerControls`
//! //    - `w9_untap_rule.rs:638` Frightshroud Courier (dist=30): `optional_source` predicate/controller_relation filter
//! //    - `continuous.rs:2716` Sightless Brawler (dist=25): paired attached grant needs `intrinsic-attack-not-alone-v1`
//! //    - `combat_restrictions.rs:977` Noggle Bandit (dist=9): allowed-blocker `keywords_none: ["Defender"]`
//! //    - `combat/restrictions.rs:41` Lydia Frye / Duskmantle Operative / Azure Beastbinder (dist=6+2+2=10):
//! //      `BlockerRestriction::validate` must allow `PowerBound::AtLeast(_)`
//! //    - `tap_state.rs:79` Kill Switch (dist=6): `SetPublicTapState` lacks `while_source_remains_tapped` duration
//! //    - `tap_state.rs:72` Najeela, the Blade-Blossom (dist=4): lacks `extra_combat_after_untap` / `Operation::ExtraCombatPhase`
//! //    - `combat_restrictions.rs:626` Silent Arbiter (dist=3): needs global block cap (`global-maximum-1-block-v1`)
//! //    - `w9_combat_extra.rs` EXPLORE_EVENTS Lieutenant Hikaru Sulu (dist=2): `("permanent.tap", "battlefield")` not admitted
//! //    - `combat_restrictions.rs:1347` Brainwash (dist=2): `AttackTaxScope` lacks `Attached`
//! //    - `w9_untap_rule.rs:330` Bombur, Gentle Dreamer (dist=2): `public_condition.scope = "source_controller_without_enduring_story"`
//!
//! // W8M_AUDIT (zero-compile, existing `artifacts/` variants only):
//! // - `lowering/w8_combat_ext.rs` (NOT imported — compile defects + no existing variants):
//! //   - `CantAttackUnlessDefendingPlayerControls` (`intrinsic-defending-player-battlefield-attack-unless-v1`):
//! //     missing `DeclarationRestriction` variant; `ControllerSeatBinding::DefendingPlayer` returns `false`
//! //     unconditionally (`artifacts/object_predicate.rs:738`).
//! //   - `SourceBlockPair` (`source_block_pair` v1/v2): missing `DeclarationRestriction` / `Operation` variants.
//! //   - `GlobalCombatCap` (`global-maximum-{N}-{attack|block}-v1`): missing `DeclarationRestriction` / `AbilityKind` variants.
//! //   - Compile defects noted in read-only `w8_combat_ext.rs` (out of scope to fix):
//! //     `context::has_exact_keys` called with 2 args expecting `bool` (lines 540, 630, 641, 675;
//! //     actual `context.rs:574` takes 3 args and returns `LoweringResult<&Map<String, Value>>`),
//! //     and `pred.validate(schema_version)` (line 387; actual `object_predicate.rs:649` takes 0 args).
//! // - `lowering/w8_static_speed_exert.rs` (NOT imported — no existing variants, static/activation scope):
//! //   - `ability.static.start-your-engines.v1`: missing `AbilityKind::StartYourEngines` (target: `continuous.rs`).
//! //   - `continuous.control.attached-source.v1`: missing `AbilityKind::AttachedSourceControl` (target: `continuous.rs`).
//! //   - `ability.static.exert-as-attacks.v1`: missing `AbilityKind::ExertAsAttacks` (target: `continuous.rs`).
//! //   - `activation_limit "power_up_once"`: missing `ActivationUseLimit::PowerUpOnce` (target: `activations.rs`).
//! //   - Signatures verified clean against `context.rs` and `input.rs`.
//! // - No additional lossless schema-v6 lowering path exists on current `artifacts/` variants;
//! //   existing closed paths remain `lower_tap_targets` (plain 3-key shape -> `TapTarget`/`Sequence`)
//! //   and `lower_tap_ext` (`$target.0` -> `TapTarget`, `$source.zone_object` -> `SetPublicTapState`).
//!
//! Every `pub(super) fn lower_*` handler matches `instructions::Handler`:
//! `fn(&LoweringContext<'_>, &Map<String, Value>, &[TargetRequirement], &mut Vec<TokenDefinition>) -> LoweringResult<Operation>`.

use std::collections::BTreeSet;

use serde_json::{Map, Value};

use _np_rules_native::game::artifacts::{CardType, TokenDefinition};
use _np_rules_native::game::artifacts::action_targets::TargetRequirement;
use _np_rules_native::game::artifacts::instruction::Operation;
use _np_rules_native::game::artifacts::object_predicate::ObjectPredicate;
use _np_rules_native::game::state::Zone;

use super::context::{LoweringContext, LoweringResult, err, str_field, exact_keys};
use super::targets::is_permanent_target_list;

fn require_exact_keys(op: &str, map: &Map<String, Value>, expected: &[&str]) -> LoweringResult<()> {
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

// ============================================================================
// Closed lowerers backed by existing `Operation::*` variants
// ============================================================================

/// Lower `tap_targets` into [`Operation::TapTarget`] (single plain target) or
/// [`Operation::Sequence`] of [`Operation::TapTarget`] (multiple plain targets),
/// or [`Operation::Sequence`] of `[TapTarget, ProhibitNextUntap { steps: 1 }]`
/// pairs when `prohibit_next_untap: true` (Wave 8N-5 / 8W-3).
///
/// Corpus audit (70/80 `tap_targets` nodes match these exact shapes):
/// - Plain 3-key shape (58 nodes):
///   - `{"op": "tap_targets", "cards": "$targets", "maximum_targets": 1}` (21)
///   - `{"op": "tap_targets", "cards": "$targets", "maximum_targets": 2}` (27, e.g. Amazing Acrobatics)
///   - `{"op": "tap_targets", "cards": "$targets", "maximum_targets": 3}` (8)
///   - `{"op": "tap_targets", "cards": "$targets", "maximum_targets": 4}` (2)
/// - `prohibit_next_untap: true` 4-key shape (12 nodes):
///   - `{"op": "tap_targets", "cards": "$targets", "maximum_targets": 1, "prohibit_next_untap": true}` (1: Tamiyo, Compleated Sage)
///   - `{"op": "tap_targets", "cards": "$targets", "maximum_targets": 2, "prohibit_next_untap": true}` (11: Snow Day, Sudden Storm, Frost Breath, Chilling Grasp, Will of the Naga, Frostveil Ambush, Said // Done, Decision Paralysis, Adverse Conditions, Tamiyo, Field Researcher, Saiba Trespassers)
///
/// Riders that fail closed explicitly:
/// - `announced_target_count` (8 nodes, e.g. `cast_x_effect_amount` / `selected_target_count`)
/// - `grouped_controller_tap_state_version` (1 node)
/// - `$target_group.*` bindings (1 node)
/// - non-boolean `prohibit_next_untap` or extra unsupported keys
pub(super) fn lower_tap_targets(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if map.contains_key("announced_target_count") {
        return Err(err(
            "tap_targets with `announced_target_count` (dynamic X/selected count) is outside the closed Operation::TapTarget contract",
        ));
    }
    if map.contains_key("grouped_controller_tap_state_version") {
        return Err(err(
            "tap_targets with `grouped_controller_tap_state_version` is outside the closed Operation::TapTarget contract",
        ));
    }
    if ctx.schema_version < 6 {
        return Err(err("tap_targets requires schema version 6+"));
    }
    let has_prohibit = map.contains_key("prohibit_next_untap");
    if has_prohibit {
        require_exact_keys(
            "tap_targets",
            map,
            &["op", "cards", "maximum_targets", "prohibit_next_untap"],
        )?;
    } else {
        require_exact_keys("tap_targets", map, &["op", "cards", "maximum_targets"])?;
    }
    let prohibit_next_untap = match map.get("prohibit_next_untap") {
        None => false,
        Some(Value::Bool(value)) => *value,
        Some(_) => {
            return Err(err("tap_targets requires boolean `prohibit_next_untap`"));
        }
    };
    if str_field(map, "cards") != Some("$targets") {
        return Err(err("tap_targets requires `cards: \"$targets\"`"));
    }
    let max_targets = map
        .get("maximum_targets")
        .and_then(Value::as_u64)
        .filter(|&n| n >= 1)
        .ok_or_else(|| err("tap_targets requires positive integer `maximum_targets`"))?;
    let max_usize = usize::try_from(max_targets)
        .map_err(|_| err("tap_targets `maximum_targets` overflows usize"))?;
    if targets.is_empty() || targets.len() > max_usize {
        return Err(err(format!(
            "tap_targets target count {} is outside 1..={max_usize}",
            targets.len()
        )));
    }
    if targets.len() > usize::from(u8::MAX) {
        return Err(err("tap_targets target count exceeds u8 slot range"));
    }
    if !targets.iter().all(TargetRequirement::is_battlefield_object) {
        return Err(err(
            "tap_targets requires battlefield permanent target requirements only",
        ));
    }
    if prohibit_next_untap {
        let mut body = Vec::with_capacity(targets.len() * 2);
        for slot in 0..targets.len() as u8 {
            body.push(Operation::TapTarget { target: slot });
            body.push(Operation::ProhibitNextUntap {
                target: slot,
                steps: 1,
            });
        }
        return Ok(Operation::Sequence { body });
    }
    if targets.len() == 1 {
        return Ok(Operation::TapTarget { target: 0 });
    }
    let body = (0..targets.len() as u8)
        .map(|slot| Operation::TapTarget { target: slot })
        .collect();
    Ok(Operation::Sequence { body })
}

fn is_battlefield_permanent_target(targets: &[TargetRequirement]) -> bool {
    is_permanent_target_list(targets)
        || matches!(
            targets,
            [TargetRequirement::ObjectAlternatives { predicates }]
                if !predicates.is_empty()
                    && predicates
                        .iter()
                        .all(|predicate| predicate.zones.as_slice() == [Zone::Battlefield])
        )
}

/// Extended `tap` handler preserving closed `$target.0` -> [`Operation::TapTarget`]
/// and lowering `$source.zone_object` / `$source` -> [`Operation::SetPublicTapState`]
/// with `ObjectPredicate { zones: [Battlefield], is_source: true, .. }`, while
/// emitting exact missing-variant diagnostics for the remaining non-target
/// `tap` bindings (`source_attachment` / Waterknot / Freed from the Real,
/// `$event.damaged_permanent`, `$event.block_counterpart`).
pub(super) fn lower_tap_ext(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if map.contains_key("tap_enchanted_unattach_equipment") {
        return Err(err(
            "tap with `tap_enchanted_unattach_equipment` requires missing Operation::TapAttachedAndUnattachEquipment",
        ));
    }
    require_exact_keys("tap", map, &["op", "card"])?;
    match map.get("card") {
        Some(Value::String(binding)) if binding == "$target.0" => {
            if targets.len() != 1 {
                return Err(err("tap requires `$target.0` and exactly one target"));
            }
            if ctx.schema_version >= 6 {
                if !is_battlefield_permanent_target(targets) {
                    return Err(err("tap requires a battlefield permanent target"));
                }
                return Ok(Operation::TapTarget { target: 0 });
            }
            Err(err("tap requires schema version 6+"))
        }
        Some(Value::Object(obj))
            if obj.get("kind").and_then(Value::as_str) == Some("source_attachment")
                && matches!(
                    obj.get("relation").and_then(Value::as_str),
                    Some("enchanted_object" | "equipped_object")
                ) =>
        {
            let relation = obj.get("relation").and_then(Value::as_str).unwrap_or("");
            if !exact_keys(
                obj,
                &["kind", "relation", "required_card_type", "schema_version"],
            ) {
                return Err(err(
                    "tap `source_attachment` descriptor has unexpected fields",
                ));
            }
            let required_type = obj
                .get("required_card_type")
                .and_then(Value::as_str)
                .ok_or_else(|| err("tap `source_attachment` requires string `required_card_type`"))?;
            let schema_version = obj
                .get("schema_version")
                .and_then(Value::as_u64)
                .ok_or_else(|| err("tap `source_attachment` requires integer `schema_version`"))?;
            if ctx.schema_version < 6 {
                return Err(err(format!(
                    "tap on `source_attachment` (`{relation}`, required_card_type={required_type}, schema_version={schema_version}) requires schema version 6+"
                )));
            }
            if !targets.is_empty() {
                return Err(err("tap on `source_attachment` requires zero targets"));
            }
            let types_all = match required_type {
                "creature" => vec![CardType::Creature],
                "land" => vec![CardType::Land],
                "artifact" => vec![CardType::Artifact],
                "enchantment" => vec![CardType::Enchantment],
                "planeswalker" => vec![CardType::Planeswalker],
                "battle" => vec![CardType::Battle],
                "permanent" | "any" => Vec::new(),
                other => {
                    return Err(err(format!(
                        "tap `source_attachment` has unsupported required_card_type `{other}`"
                    )));
                }
            };
            Ok(Operation::SetPublicTapState {
                predicate: ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    types_all,
                    is_source_attached_object: Some(true),
                    ..ObjectPredicate::default()
                },
                tapped: true,
                exclude_source: false,
                target_player: None,
            })
        }
        Some(Value::String(binding)) if binding == "$source.zone_object" || binding == "$source" => {
            if ctx.schema_version < 6 {
                return Err(err(format!(
                    "tap on `{binding}` requires schema version 6+"
                )));
            }
            if !targets.is_empty() {
                return Err(err(format!("tap on `{binding}` requires zero targets")));
            }
            Ok(Operation::SetPublicTapState {
                predicate: ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    is_source: true,
                    ..ObjectPredicate::default()
                },
                tapped: true,
                exclude_source: false,
                target_player: None,
            })
        }
        Some(Value::String(binding))
            if binding == "$event.damaged_permanent" || binding == "$event.block_counterpart" =>
        {
            Err(err(format!(
                "tap on `{binding}` requires missing variant Operation::TapEventObject"
            )))
        }
        Some(Value::String(binding)) if binding.starts_with("$target_group.") => Err(err(format!(
            "tap on `{binding}` requires target-group slot resolution"
        ))),
        _ => Err(err("tap requires `$target.0` and exactly one target")),
    }
}

// ============================================================================
// Explicitly fail-closed gap handlers (no existing `Operation::*` variant)
// ============================================================================

/// `choose_untap_lands` (Palinchron, `dist=13` / `solo=12`) — fails closed until
/// a native `Operation::ChooseUntapLands { player, maximum, controller_scope }`
/// variant exists.
pub(super) fn lower_choose_untap_lands(
    _ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    _targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    let max = map
        .get("maximum")
        .and_then(Value::as_u64)
        .map(|n| n.to_string())
        .unwrap_or_else(|| "<non-int>".to_string());
    let scope = str_field(map, "controller_scope").unwrap_or("<missing>");
    Err(err(format!(
        "choose_untap_lands (maximum={max}, controller_scope={scope:?}) requires missing variant Operation::ChooseUntapLands"
    )))
}

/// `opponent_choose_lone_blocker` (Goblin War Cry, `dist=2` / `solo=2`) — fails
/// closed until a native `Operation::OpponentChooseLoneBlocker` variant exists.
pub(super) fn lower_opponent_choose_lone_blocker(
    _ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    _targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    let restriction = str_field(map, "restriction").unwrap_or("<missing>");
    Err(err(format!(
        "opponent_choose_lone_blocker (restriction={restriction:?}) requires missing variant Operation::OpponentChooseLoneBlocker"
    )))
}

/// `temporary_protected_attack_payment` (Forbidding Spirit, `dist=2` / `solo=1`)
/// — fails closed until a native `Operation::TemporaryProtectedAttackPayment`
/// variant exists.
pub(super) fn lower_temporary_protected_attack_payment(
    _ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    _targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    let template = map
        .get("cost")
        .and_then(Value::as_object)
        .and_then(|c| c.get("template_id"))
        .and_then(Value::as_str)
        .unwrap_or("<missing>");
    Err(err(format!(
        "temporary_protected_attack_payment (template_id={template:?}) requires missing variant Operation::TemporaryProtectedAttackPayment"
    )))
}

/// `choose_option` with `reselect_attack_batch` (Tuvok, Chief Tactical Officer,
/// `dist=2` / `solo=2`) — fails closed until a native
/// `Operation::ReselectAttackBatch` variant exists.
pub(super) fn lower_reselect_attack_batch(
    _ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    _targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    let batch = str_field(map, "reselect_attack_batch").unwrap_or("<missing>");
    Err(err(format!(
        "`choose_option` has unsupported field or marker subsystem `reselect_attack_batch` ({batch:?}); requires Operation::ReselectAttackBatch"
    )))
}

/// `choose_option` with `attacking_card_entry` (Yore-Tiller Nephilim, `dist=2`
/// / `solo=1`) — fails closed until a native `Operation::MoveCardAttacking`
/// variant exists.
pub(super) fn lower_attacking_card_entry(
    _ctx: &LoweringContext<'_>,
    _map: &Map<String, Value>,
    _targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    Err(err(
        "`choose_option` has unsupported field or marker subsystem `attacking_card_entry`; requires Operation::MoveCardAttacking",
    ))
}

/// `prohibit_next_untap` with player-scoped `scope` (Kefnet's Last Word,
/// `dist=3` / `solo=3`) — fails closed until a native player/set untap
/// prohibition `Operation` exists (`Operation::ProhibitNextUntap` only carries
/// `{ target: u8, steps: u8 }`).
pub(super) fn lower_prohibit_next_untap_player_scope(
    _ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    _targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    let scope = str_field(map, "scope").unwrap_or("<missing>");
    Err(err(format!(
        "prohibit_next_untap player-scoped set (`scope: {scope}`) requires a player/set untap prohibition Operation"
    )))
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::lowering::input::{AbilityIR, CardProgram, CardRecord, FaceIR};
    use _np_rules_native::game::artifacts::CardType;
    use serde_json::json;

    fn make_ctx_data() -> (CardRecord, CardProgram) {
        let ability = AbilityIR {
            key: "a1".to_string(),
            ability_id: "a1".to_string(),
            event: "resolve".to_string(),
            active_zone: "stack".to_string(),
            destination: Some("graveyard".to_string()),
            trust_level: "trusted".to_string(),
            capability_dependencies: Vec::new(),
            coverage: vec!["generated_oracle_ir".to_string()],
            effects: Vec::new(),
            provenance: json!({ "face_id": "front" }),
            ..Default::default()
        };
        let record = CardRecord {
            oracle_id: "card-w7".to_string(),
            name: "Test Card".to_string(),
            faces: vec![FaceIR {
                face_id: "front".to_string(),
                name: "Test Card".to_string(),
                type_line: "Instant".to_string(),
                ..Default::default()
            }],
            ..Default::default()
        };
        let program = CardProgram {
            oracle_id: "card-w7".to_string(),
            abilities: vec![ability],
            ..Default::default()
        };
        (record, program)
    }

    fn creature_target() -> TargetRequirement {
        TargetRequirement::Object {
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                types_all: vec![CardType::Creature],
                ..ObjectPredicate::default()
            },
        }
    }

    fn as_map(value: Value) -> Map<String, Value> {
        match value {
            Value::Object(map) => map,
            other => panic!("expected JSON object, got {other:?}"),
        }
    }

    #[test]
    fn tap_targets_accepts_single_and_multi_plain_shapes() {
        let (record, program) = make_ctx_data();
        let ctx = LoweringContext::new(&record, &program, 6);
        let mut defs = Vec::new();

        let single = as_map(json!({
            "op": "tap_targets",
            "cards": "$targets",
            "maximum_targets": 1
        }));
        assert_eq!(
            lower_tap_targets(&ctx, &single, &[creature_target()], &mut defs).unwrap(),
            Operation::TapTarget { target: 0 }
        );

        let double = as_map(json!({
            "op": "tap_targets",
            "cards": "$targets",
            "maximum_targets": 2
        }));
        assert_eq!(
            lower_tap_targets(
                &ctx,
                &double,
                &[creature_target(), creature_target()],
                &mut defs
            )
            .unwrap(),
            Operation::Sequence {
                body: vec![
                    Operation::TapTarget { target: 0 },
                    Operation::TapTarget { target: 1 },
                ],
            }
        );
    }

    #[test]
    fn tap_targets_accepts_single_and_multi_prohibit_next_untap() {
        let (record, program) = make_ctx_data();
        let ctx = LoweringContext::new(&record, &program, 6);
        let mut defs = Vec::new();

        // Single-target freeze (e.g. Tamiyo, Compleated Sage).
        let single_freeze = as_map(json!({
            "op": "tap_targets",
            "cards": "$targets",
            "maximum_targets": 1,
            "prohibit_next_untap": true
        }));
        assert_eq!(
            lower_tap_targets(&ctx, &single_freeze, &[creature_target()], &mut defs).unwrap(),
            Operation::Sequence {
                body: vec![
                    Operation::TapTarget { target: 0 },
                    Operation::ProhibitNextUntap {
                        target: 0,
                        steps: 1,
                    },
                ],
            }
        );

        // Multi-target freeze (e.g. Snow Day / Sudden Storm / Frost Breath).
        let double_freeze = as_map(json!({
            "op": "tap_targets",
            "cards": "$targets",
            "maximum_targets": 2,
            "prohibit_next_untap": true
        }));
        assert_eq!(
            lower_tap_targets(
                &ctx,
                &double_freeze,
                &[creature_target(), creature_target()],
                &mut defs
            )
            .unwrap(),
            Operation::Sequence {
                body: vec![
                    Operation::TapTarget { target: 0 },
                    Operation::ProhibitNextUntap {
                        target: 0,
                        steps: 1,
                    },
                    Operation::TapTarget { target: 1 },
                    Operation::ProhibitNextUntap {
                        target: 1,
                        steps: 1,
                    },
                ],
            }
        );

        // Explicit `prohibit_next_untap: false` behaves as plain tap_targets.
        let false_freeze = as_map(json!({
            "op": "tap_targets",
            "cards": "$targets",
            "maximum_targets": 1,
            "prohibit_next_untap": false
        }));
        assert_eq!(
            lower_tap_targets(&ctx, &false_freeze, &[creature_target()], &mut defs).unwrap(),
            Operation::TapTarget { target: 0 }
        );
    }

    #[test]
    fn tap_targets_rejects_riders_bad_counts_and_non_battlefield_targets() {
        let (record, program) = make_ctx_data();
        let ctx = LoweringContext::new(&record, &program, 6);
        let ctx_v5 = LoweringContext::new(&record, &program, 5);
        let mut defs = Vec::new();

        // Non-boolean `prohibit_next_untap` fails closed.
        let bad_bool_str = as_map(json!({
            "op": "tap_targets",
            "cards": "$targets",
            "maximum_targets": 2,
            "prohibit_next_untap": "yes"
        }));
        assert!(
            lower_tap_targets(
                &ctx,
                &bad_bool_str,
                &[creature_target(), creature_target()],
                &mut defs
            )
            .is_err()
        );

        let bad_bool_int = as_map(json!({
            "op": "tap_targets",
            "cards": "$targets",
            "maximum_targets": 1,
            "prohibit_next_untap": 2
        }));
        assert!(lower_tap_targets(&ctx, &bad_bool_int, &[creature_target()], &mut defs).is_err());

        // Extra unsupported key alongside `prohibit_next_untap` fails closed.
        let extra_key = as_map(json!({
            "op": "tap_targets",
            "cards": "$targets",
            "maximum_targets": 2,
            "prohibit_next_untap": true,
            "announced_target_count": true
        }));
        assert!(
            lower_tap_targets(
                &ctx,
                &extra_key,
                &[creature_target(), creature_target()],
                &mut defs
            )
            .is_err()
        );

        let unknown_key = as_map(json!({
            "op": "tap_targets",
            "cards": "$targets",
            "maximum_targets": 1,
            "prohibit_next_untap": true,
            "steps": 2
        }));
        assert!(lower_tap_targets(&ctx, &unknown_key, &[creature_target()], &mut defs).is_err());

        // Schema v5 rejected for both plain and `prohibit_next_untap`.
        let freeze = as_map(json!({
            "op": "tap_targets",
            "cards": "$targets",
            "maximum_targets": 2,
            "prohibit_next_untap": true
        }));
        assert!(
            lower_tap_targets(
                &ctx_v5,
                &freeze,
                &[creature_target(), creature_target()],
                &mut defs
            )
            .is_err()
        );

        // Dynamic X count fails closed.
        let dynamic = as_map(json!({
            "op": "tap_targets",
            "cards": "$targets",
            "maximum_targets": { "kind": "cast_x_effect_amount" },
            "announced_target_count": true
        }));
        assert!(lower_tap_targets(&ctx, &dynamic, &[creature_target()], &mut defs).is_err());

        // Schema v5 rejected.
        let plain = as_map(json!({
            "op": "tap_targets",
            "cards": "$targets",
            "maximum_targets": 2
        }));
        assert!(lower_tap_targets(&ctx_v5, &plain, &[creature_target()], &mut defs).is_err());

        // Empty or over-max target list rejected.
        assert!(lower_tap_targets(&ctx, &plain, &[], &mut defs).is_err());
        assert!(
            lower_tap_targets(
                &ctx,
                &plain,
                &[creature_target(), creature_target(), creature_target()],
                &mut defs
            )
            .is_err()
        );

        // Non-battlefield target rejected.
        assert!(lower_tap_targets(&ctx, &plain, &[TargetRequirement::Player], &mut defs).is_err());
    }

    #[test]
    fn tap_ext_accepts_target_and_rejects_non_target_bindings_explicitly() {
        let (record, program) = make_ctx_data();
        let ctx = LoweringContext::new(&record, &program, 6);
        let mut defs = Vec::new();

        let target_tap = as_map(json!({ "op": "tap", "card": "$target.0" }));
        assert_eq!(
            lower_tap_ext(&ctx, &target_tap, &[creature_target()], &mut defs).unwrap(),
            Operation::TapTarget { target: 0 }
        );

        let enchanted_tap = as_map(json!({
            "op": "tap",
            "card": {
                "kind": "source_attachment",
                "relation": "enchanted_object",
                "required_card_type": "creature",
                "schema_version": 1
            }
        }));
        assert_eq!(
            lower_tap_ext(&ctx, &enchanted_tap, &[], &mut defs).unwrap(),
            Operation::SetPublicTapState {
                predicate: ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    types_all: vec![CardType::Creature],
                    is_source_attached_object: Some(true),
                    ..ObjectPredicate::default()
                },
                tapped: true,
                exclude_source: false,
                target_player: None,
            }
        );

        let source_tap = as_map(json!({ "op": "tap", "card": "$source.zone_object" }));
        assert_eq!(
            lower_tap_ext(&ctx, &source_tap, &[], &mut defs).unwrap(),
            Operation::SetPublicTapState {
                predicate: ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    is_source: true,
                    ..ObjectPredicate::default()
                },
                tapped: true,
                exclude_source: false,
                target_player: None,
            }
        );

        let damaged_tap = as_map(json!({ "op": "tap", "card": "$event.damaged_permanent" }));
        let msg = lower_tap_ext(&ctx, &damaged_tap, &[], &mut defs)
            .unwrap_err()
            .to_string();
        assert!(msg.contains("Operation::TapEventObject"));

        let block_tap = as_map(json!({ "op": "tap", "card": "$event.block_counterpart" }));
        let msg = lower_tap_ext(&ctx, &block_tap, &[], &mut defs)
            .unwrap_err()
            .to_string();
        assert!(msg.contains("Operation::TapEventObject"));
    }

    #[test]
    fn tap_ext_accepts_battlefield_object_alternatives_and_rejects_invalid_alternatives() {
        let (record, program) = make_ctx_data();
        let ctx_v6 = LoweringContext::new(&record, &program, 6);
        let ctx_v5 = LoweringContext::new(&record, &program, 5);
        let mut defs = Vec::new();
        let target_tap = as_map(json!({ "op": "tap", "card": "$target.0" }));

        let stall_out_target = TargetRequirement::ObjectAlternatives {
            predicates: vec![
                ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    types_all: vec![CardType::Creature],
                    ..ObjectPredicate::default()
                },
                ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    subtypes_any: vec!["vehicle".to_string()],
                    ..ObjectPredicate::default()
                },
            ],
        };
        assert_eq!(
            lower_tap_ext(&ctx_v6, &target_tap, &[stall_out_target.clone()], &mut defs).unwrap(),
            Operation::TapTarget { target: 0 }
        );
        assert!(
            lower_tap_ext(&ctx_v5, &target_tap, &[stall_out_target], &mut defs)
                .unwrap_err()
                .to_string()
                .contains("schema version 6+")
        );

        let empty_alts = TargetRequirement::ObjectAlternatives {
            predicates: Vec::new(),
        };
        assert!(
            lower_tap_ext(&ctx_v6, &target_tap, &[empty_alts], &mut defs)
                .unwrap_err()
                .to_string()
                .contains("battlefield permanent target")
        );

        let mixed_zone_alts = TargetRequirement::ObjectAlternatives {
            predicates: vec![
                ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    types_all: vec![CardType::Creature],
                    ..ObjectPredicate::default()
                },
                ObjectPredicate {
                    zones: vec![Zone::Graveyard],
                    types_all: vec![CardType::Creature],
                    ..ObjectPredicate::default()
                },
            ],
        };
        assert!(
            lower_tap_ext(&ctx_v6, &target_tap, &[mixed_zone_alts], &mut defs)
                .unwrap_err()
                .to_string()
                .contains("battlefield permanent target")
        );
    }

    #[test]
    fn tap_ext_source_zone_object_enforces_v6_and_zero_targets() {
        let (record, program) = make_ctx_data();
        let ctx_v6 = LoweringContext::new(&record, &program, 6);
        let ctx_v5 = LoweringContext::new(&record, &program, 5);
        let mut defs = Vec::new();

        let source_tap = as_map(json!({ "op": "tap", "card": "$source.zone_object" }));

        // Pre-v6 gate rejected.
        let v5_err = lower_tap_ext(&ctx_v5, &source_tap, &[], &mut defs)
            .unwrap_err()
            .to_string();
        assert!(v5_err.contains("schema version 6+"));

        // Adjacent reject: unexpected target requirement on self-tap.
        let target_err = lower_tap_ext(&ctx_v6, &source_tap, &[creature_target()], &mut defs)
            .unwrap_err()
            .to_string();
        assert!(target_err.contains("zero targets"));

        // Adjacent reject: extra key fails closed.
        let extra = as_map(json!({
            "op": "tap",
            "card": "$source.zone_object",
            "prohibit_next_untap": true
        }));
        assert!(lower_tap_ext(&ctx_v6, &extra, &[], &mut defs).is_err());

        // Pre-v6 gate on `$target.0` also rejected.
        let target_tap = as_map(json!({ "op": "tap", "card": "$target.0" }));
        assert!(lower_tap_ext(&ctx_v5, &target_tap, &[creature_target()], &mut defs).is_err());

        // `$source` alias matches `$source.zone_object` behavior and gates.
        let source_alias = as_map(json!({ "op": "tap", "card": "$source" }));
        assert_eq!(
            lower_tap_ext(&ctx_v6, &source_alias, &[], &mut defs).unwrap(),
            Operation::SetPublicTapState {
                predicate: ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    is_source: true,
                    ..ObjectPredicate::default()
                },
                tapped: true,
                exclude_source: false,
                target_player: None,
            }
        );
        assert!(
            lower_tap_ext(&ctx_v5, &source_alias, &[], &mut defs)
                .unwrap_err()
                .to_string()
                .contains("schema version 6+")
        );
        assert!(
            lower_tap_ext(&ctx_v6, &source_alias, &[creature_target()], &mut defs)
                .unwrap_err()
                .to_string()
                .contains("zero targets")
        );

        // `source_attachment` lowers to SetPublicTapState and preserves required_card_type.
        let enchanted_perm = as_map(json!({
            "op": "tap",
            "card": {
                "kind": "source_attachment",
                "relation": "enchanted_object",
                "required_card_type": "permanent",
                "schema_version": 1
            }
        }));
        assert_eq!(
            lower_tap_ext(&ctx_v6, &enchanted_perm, &[], &mut defs).unwrap(),
            Operation::SetPublicTapState {
                predicate: ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    types_all: Vec::new(),
                    is_source_attached_object: Some(true),
                    ..ObjectPredicate::default()
                },
                tapped: true,
                exclude_source: false,
                target_player: None,
            }
        );

        let enchanted_extra = as_map(json!({
            "op": "tap",
            "card": {
                "kind": "source_attachment",
                "relation": "enchanted_object",
                "required_card_type": "creature",
                "schema_version": 1,
                "extra": true
            }
        }));
        assert!(
            lower_tap_ext(&ctx_v6, &enchanted_extra, &[], &mut defs)
                .unwrap_err()
                .to_string()
                .contains("unexpected fields")
        );

        let equipped_creature = as_map(json!({
            "op": "tap",
            "card": {
                "kind": "source_attachment",
                "relation": "equipped_object",
                "required_card_type": "creature",
                "schema_version": 2
            }
        }));
        assert_eq!(
            lower_tap_ext(&ctx_v6, &equipped_creature, &[], &mut defs).unwrap(),
            Operation::SetPublicTapState {
                predicate: ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    types_all: vec![CardType::Creature],
                    is_source_attached_object: Some(true),
                    ..ObjectPredicate::default()
                },
                tapped: true,
                exclude_source: false,
                target_player: None,
            }
        );
        assert!(
            lower_tap_ext(&ctx_v5, &equipped_creature, &[], &mut defs)
                .unwrap_err()
                .to_string()
                .contains("schema version 6+")
        );
    }

    #[test]
    fn fail_closed_gap_handlers_report_exact_missing_variants() {
        let (record, program) = make_ctx_data();
        let ctx = LoweringContext::new(&record, &program, 6);
        let mut defs = Vec::new();

        let palinchron = as_map(json!({
            "op": "choose_untap_lands",
            "player": "$controller",
            "maximum": 7,
            "controller_scope": "any"
        }));
        assert!(
            lower_choose_untap_lands(&ctx, &palinchron, &[], &mut defs)
                .unwrap_err()
                .to_string()
                .contains("Operation::ChooseUntapLands")
        );

        let war_cry = as_map(json!({
            "op": "opponent_choose_lone_blocker",
            "opponent_choose_lone_blocker_version": 1,
            "player": "$target.0",
            "restriction": "cant_block"
        }));
        assert!(
            lower_opponent_choose_lone_blocker(
                &ctx,
                &war_cry,
                &[TargetRequirement::OpponentPlayer],
                &mut defs
            )
            .unwrap_err()
            .to_string()
            .contains("Operation::OpponentChooseLoneBlocker")
        );

        let forbidding = as_map(json!({
            "op": "temporary_protected_attack_payment",
            "schema_version": 1,
            "cost": {
                "template_id": "source-controller-fixed-mana-attack-tax-player-planeswalker-v1"
            }
        }));
        assert!(
            lower_temporary_protected_attack_payment(&ctx, &forbidding, &[], &mut defs)
                .unwrap_err()
                .to_string()
                .contains("Operation::TemporaryProtectedAttackPayment")
        );

        let tuvok = as_map(json!({
            "op": "choose_option",
            "player": "$controller",
            "reselect_attack_batch": "targets"
        }));
        assert!(
            lower_reselect_attack_batch(&ctx, &tuvok, &[], &mut defs)
                .unwrap_err()
                .to_string()
                .contains("Operation::ReselectAttackBatch")
        );

        let yore = as_map(json!({
            "op": "choose_option",
            "player": "$controller",
            "attacking_card_entry": { "op": "move" }
        }));
        assert!(
            lower_attacking_card_entry(&ctx, &yore, &[], &mut defs)
                .unwrap_err()
                .to_string()
                .contains("Operation::MoveCardAttacking")
        );

        let kefnet = as_map(json!({
            "op": "prohibit_next_untap",
            "player": "$controller",
            "schema_version": 2,
            "scope": "lands"
        }));
        assert!(
            lower_prohibit_next_untap_player_scope(&ctx, &kefnet, &[], &mut defs)
                .unwrap_err()
                .to_string()
                .contains("scope: lands")
        );
    }
}
