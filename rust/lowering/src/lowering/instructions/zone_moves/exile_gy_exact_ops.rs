//! Closed lowerers for `"exile_public_graveyard_card"`, `"exile_public_graveyard_targets"`,
//! and `"choose_target_player_graveyard_exile"` (split verbatim from `w9_gy_exact_ops.rs`).

use serde_json::{Map, Value};

use _np_rules_native::game::artifacts::TokenDefinition;
use _np_rules_native::game::artifacts::action_targets::TargetRequirement;
use _np_rules_native::game::artifacts::instruction::Operation;

use crate::lowering::context::{LoweringContext, LoweringResult, err, is_spell_source};
use crate::lowering::instructions::zone_moves::graveyard_return_gy_exact_ops::{
    is_cast_x_amount_descriptor, is_graveyard_object_target, require_exact_keys,
    require_positive_u32, require_str,
};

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

fn is_player_target(target: &TargetRequirement) -> bool {
    matches!(
        target,
        TargetRequirement::Player
            | TargetRequirement::OpponentPlayer
            | TargetRequirement::TargetController
    )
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
pub(crate) fn lower_exile_public_graveyard_card(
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

/// Exile an optional same-graveyard selection and condition a fixed drain on the actual result.
pub(crate) fn lower_same_graveyard_exile_with_drain(
    ctx: &LoweringContext<'_>,
    effect: &Value,
    targets: &[TargetRequirement],
    groups: &[_np_rules_native::game::artifacts::action_targets::TargetGroup],
) -> LoweringResult<Operation> {
    use _np_rules_native::game::artifacts::action_targets::TargetGroup;
    let expected = serde_json::json!({
        "op":"exile_public_graveyard_targets","cards":"$targets","maximum_targets":2,
        "followup":{"outcome":"drain_two_once","schema_version":1,"scope":"up_to_two_same_graveyard"}
    });
    if ctx.schema_version < 6 || !targets.is_empty() || ctx.current_mode.is_some()
        || ctx.has_instruction_children() || ctx.current_instruction_index != Some(0)
        || !ctx.current_ability.is_some_and(|ability|
            (ability.event.as_str(), ability.active_zone.as_str()) == ("permanent.enter.self", "battlefield")
            && ability.effects.as_slice() == std::slice::from_ref(&expected)
            && ["card.exile.public_graveyard_targeted_outcomes", "life.change.effect", "target.revalidate_resolution"]
                .into_iter().all(|capability| ability.has_capability(capability)))
        || effect != &expected || groups != [TargetGroup::same_owner_graveyard_cards(2)]
    {
        return Err(err("graveyard exile drain requires its exact optional same-owner group"));
    }
    Ok(Operation::ExileSameGraveyardThenDrain)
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
pub(crate) fn lower_exile_public_graveyard_targets(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    const OP: &str = "exile_public_graveyard_targets";

    if let Some(followup) = map.get("followup") {
        use crate::lowering::context::is_event_zone;
        use super::super::helpers::has_all_caps;
        use _np_rules_native::game::artifacts::ObjectPredicate;
        use _np_rules_native::game::state::Zone;
        use serde_json::json;
        let exact = json!({
            "op":OP,"cards":"$targets","maximum_targets":1,
            "followup":{"outcome":"create_one_food","schema_version":1,"scope":"one"}
        });
        let public_card = ObjectPredicate { zones: vec![Zone::Graveyard], ..Default::default() };
        if ctx.schema_version == 6 && is_event_zone(ctx, "activate", "battlefield")
            && ctx.current_mode.is_none() && !ctx.has_instruction_children()
            && ctx.current_instruction_index == Some(0)
            && ctx.current_ability.is_some_and(|ability| ability.effects == [exact.clone()])
            && exact.as_object() == Some(map)
            && matches!(targets, [TargetRequirement::Object { predicate }]
                | [TargetRequirement::AnyGraveyard { predicate, maximum_mana_value: None }]
                    if *predicate == public_card)
            && has_all_caps(ctx, &["card.exile.public_graveyard",
                "card.exile.public_graveyard_targeted_outcomes", "life.change.effect",
                "resolution.effect.fixed_homogeneous_target_set", "target.revalidate_resolution",
                "token.creation.fixed_definition"])
        {
            let token = json!({
                "op":"create_token","controller":"$controller","quantity":1,"name":"Food Token",
                "characteristics":{"activated_ability_profile":"two_tap_sac_gain_three_life_v1",
                    "display_text":"{2}, {T}, Sacrifice this token: You gain 3 life.",
                    "literal_token_name_version":1,"type_line":"Token Artifact — Food"}
            });
            return super::exile::exile_creature_token_sequence(ctx, &token, derivatives);
        }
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

/// Closed fail-closed lowerer for `"choose_target_player_graveyard_exile"` (6 corpus occ, 6 blocked).
///
/// Crucially, `Operation::MovePublicZoneSet { selection: PublicZoneSelection::Filtered { origin: Graveyard, destination: Exile, scope: TargetPlayer { slot: 0 }, .. } }`
/// exiles **every** card in the target player's graveyard, NOT a single card chosen by that player.
/// Failing closed preserves exact CR semantics until an interactive single-card choice variant exists.
pub(crate) fn lower_choose_target_player_graveyard_exile(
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
    #[test]
    fn graveyard_food_requires_the_exact_one_target_followup() {
        use crate::lowering::context::LoweringContext;
        use crate::lowering::instructions::zone_moves::destruction::tests::make_ctx_data;
        use _np_rules_native::game::artifacts::ObjectPredicate;
        use _np_rules_native::game::artifacts::instruction_path::InstructionBranch;
        use _np_rules_native::game::state::Zone;
        let effect = serde_json::json!({
            "op":"exile_public_graveyard_targets","cards":"$targets","maximum_targets":1,
            "followup":{"outcome":"create_one_food","schema_version":1,"scope":"one"}
        });
        let build = |value: serde_json::Value, targets: &[TargetRequirement]| {
            let (record, program) = make_ctx_data("activate", "battlefield", vec![
                "card.exile.public_graveyard", "card.exile.public_graveyard_targeted_outcomes",
                "life.change.effect", "resolution.effect.fixed_homogeneous_target_set",
                "target.revalidate_resolution", "token.creation.fixed_definition",
            ], vec![value.clone()]);
            let ctx = LoweringContext::new(&record, &program, 6)
                .for_ability(&program.abilities[0]).unwrap().for_instruction(0);
            let mut tokens = Vec::new();
            let output = lower_exile_public_graveyard_targets(
                &ctx, value.as_object().unwrap(), targets, &mut tokens,
            );
            (output, tokens)
        };
        let targets = [TargetRequirement::Object { predicate: ObjectPredicate {
            zones: vec![Zone::Graveyard], ..Default::default()
        } }];
        let (op, tokens) = build(effect.clone(), &targets);
        assert!(matches!(op.unwrap(), Operation::Sequence { .. }));
        assert_eq!(tokens.len(), 1);
        assert_eq!(tokens[0].subtypes, ["food"]);
        assert_eq!(tokens[0].instruction_path.as_ref().unwrap().children()[1].branch, InstructionBranch::Then);
        let mut wrong = effect.clone();
        wrong["followup"]["scope"] = serde_json::json!("each");
        assert!(build(wrong, &targets).0.is_err());
        assert!(build(effect, &[TargetRequirement::Creature]).0.is_err());
    }

    use super::*;
    use crate::lowering::input::{AbilityIR, CardProgram, CardRecord, FaceIR};
    use _np_rules_native::game::artifacts::CardType;
    use _np_rules_native::game::artifacts::object_predicate::ObjectPredicate;
    use _np_rules_native::game::state::Zone;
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
    fn two_card_graveyard_exile_keeps_the_same_owner_constraint() {
        use crate::lowering::{instructions::lower_instruction_with_groups, targets::lower_target_group};
        for event in ["activate", "permanent.enter.self", "permanent.leave.self"] {
            let (rec, prog) = make_ctx(event, "battlefield", 6);
            let base = LoweringContext::new(&rec, &prog, 6);
            let ctx = base.for_ability(&prog.abilities[0]).unwrap().for_instruction(0);
            let mut group = lower_target_group(&ctx, &json!({
                "zones":["graveyard"],"categories":["card"],"owner_relation":"any",
                "same_owner":true,"up_to":2
            })).unwrap();
            let node = json!({"op":"exile_public_graveyard_targets","cards":"$targets","maximum_targets":2});
            let result = lower_instruction_with_groups(&ctx, &node, &[], &[group.clone()], &mut vec![]);
            if event == "permanent.leave.self" {
                assert!(result.is_err());
            } else {
                assert_eq!(result.unwrap(), Operation::ExileTargets { targets: vec![0, 1] });
            }
            group.same_owner = false;
            assert!(lower_instruction_with_groups(&ctx, &node, &[], &[group], &mut vec![]).is_err());
        }
    }

    #[test]
    fn opposing_return_keeps_one_owner_and_offsets_the_independent_result() {
        use crate::lowering::{instructions::lower_instruction_with_groups, targets::lower_target_groups};
        for count in [2u8, 3] {
            let (record, mut program) = make_ctx("activate", "battlefield", 6);
            let followup = if count == 2 {
                json!({"categories":["permanent"],"count":1,"id":"clause_1","zones":["battlefield"],
                       "types_any":["creature"],"combat_state":"attacking"})
            } else {
                json!({"categories":["card"],"count":1,"id":"clause_1","owner_relation":"you",
                       "types_any":["creature"],"zones":["graveyard"]})
            };
            let schema = json!({"groups":[{"categories":["card"],"count":count,"id":"clause_0",
                "owner_relation":"opponent","same_owner":true,"zones":["graveyard"]},followup]});
            program.abilities[0].capability_dependencies = vec![
                "card.return.opponent_graveyard_to_owner_hand".into(), "target.revalidate_resolution".into(),
            ];
            program.abilities[0].target_schema = Some(schema.clone());
            program.abilities[0].effects = vec![
                json!({"op":"return_opposing_graveyard_targets_to_owner_hand",
                       "cards":"$target_group.clause_0","maximum_targets":count}),
                if count == 2 { json!({"op":"destroy","card":"$target_group.clause_1.0"}) }
                else { json!({"op":"reanimate","card":"$target_group.clause_1.0",
                    "controller":"$controller","tapped":false}) },
            ];
            let base = LoweringContext::new(&record, &program, 6);
            let ctx = base.for_ability(&program.abilities[0]).unwrap();
            let mut groups = lower_target_groups(&ctx, &schema).unwrap();
            let lower = |index: usize, groups: &[_np_rules_native::game::artifacts::action_targets::TargetGroup]| {
                lower_instruction_with_groups(&ctx.for_instruction(index), &program.abilities[0].effects[index],
                    &[], groups, &mut vec![])
            };
            assert_eq!(lower(0, &groups).unwrap(), Operation::ReturnToHandTargets { targets:(0..count).collect() });
            assert_eq!(lower(1, &groups).unwrap().target_slot(), Some(usize::from(count)));
            groups[0].same_owner = false;
            assert!(lower(0, &groups).is_err());
        }
    }

    #[test]
    fn grouped_graveyard_exile_checks_binding_and_maximum() {
        use crate::lowering::instructions::lower_instruction_with_groups;
        use crate::lowering::targets::lower_target_group;
        for (event, zone) in [("resolve", "stack"), ("activate", "battlefield")] {
            let (rec, prog) = make_ctx(event, zone, 6);
            let base = LoweringContext::new(&rec, &prog, 6);
            let ctx = base.for_ability(&prog.abilities[0]).unwrap().for_instruction(0);
            let group = lower_target_group(&ctx, &json!({
                "zones":["graveyard"], "categories":["card"], "owner_relation":"any",
                "same_owner":true, "up_to":3
            })).unwrap();
            let lower = |node: &Value| lower_instruction_with_groups(
                &ctx, node, &[], std::slice::from_ref(&group), &mut Vec::new(),
            );
            let node = json!({
                "op":"exile_public_graveyard_targets", "cards":"$targets", "maximum_targets":3
            });
            assert_eq!(lower(&node).unwrap(), Operation::ExileTargets { targets: vec![0, 1, 2] });
            for (key, value) in [
                ("maximum_targets", json!(2)),
                ("cards", json!("$target.0")),
                ("owner_seat", json!("$controller")),
            ] {
                let mut bad = node.clone();
                bad[key] = value;
                assert!(lower(&bad).is_err());
            }
        }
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
}
