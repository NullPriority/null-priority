//! Graveyard casting permission lowering handlers.
//!
//! Extracted verbatim from `w7_inst_graveyard_mill.rs`.

use serde_json::{Map, Value};

use _np_rules_native::game::artifacts::TokenDefinition;
use _np_rules_native::game::artifacts::action_targets::TargetRequirement;
use _np_rules_native::game::artifacts::instruction::Operation;

use crate::lowering::context::{LoweringContext, LoweringResult, err};
use crate::lowering::instructions::zone_moves::graveyard_return::{
    require_exact_keys, require_positive_u32, require_str, require_u16_eq,
};
// [refactor] split from w8_graveyard_hand_ext

pub(crate) const GRANTED_ESCAPE_HANDLER_ID: &str = "permission.cast.source-granted-escape.v1";

pub(crate) fn lower_cast_targeted_graveyard_spell(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    crate::lowering::cast_permissions::targeted_graveyard::lower_cast_targeted_graveyard_spell(
        ctx, map, targets, derivatives,
    )
}

// ---------------------------------------------------------------------------
// 6. choose_option entry_return_payment_version (dist=16, solo=16, ex: Waterspout Djinn)
// ---------------------------------------------------------------------------

/// Lowers all 16 real `entry_return_payment_version: 1` corpus shapes
/// (Waterspout Djinn, Faerie Impostor, Quickling, Darigaaz's Caldera, etc.)
/// onto:
/// `Operation::OfferOptionalPayment { payer: Controller, cost: OptionalPaymentCost::ReturnToOwnerHand { predicate, amount }, then_body: vec![], else_body: vec![Operation::SacrificeSource] }`.
///
/// Both `Operation::validate()` (`artifacts/instruction.rs:1461`) and
/// `effects::optional_payment` permit empty `then_body` when `else_body` is non-empty.

pub(crate) fn lower_graveyard_flashback(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    use _np_rules_native::game::artifacts::instruction::CastPermissionGrant;
    use _np_rules_native::game::artifacts::CardType;
    use _np_rules_native::game::state::Zone;
    let fail = || err("flashback grant requires the exact untargeted spell set or its one own graveyard spell target");
    let ability = ctx.current_ability.ok_or_else(fail)?;
    let modal_set = ctx.current_mode.is_some()
        && ability.event == "resolve" && ability.active_zone == "stack" && targets.is_empty()
        && ctx.current_instruction_index == Some(0)
        && ability.target_schema.as_ref().is_some_and(|schema| {
            schema["cast_mode_limit"] == serde_json::json!({"condition":"controls_commander","schema_version":1})
                && schema["modes"].as_object().is_some_and(|modes| modes.len() == 2)
                && schema["modes"]["mode_2"]["effects"] == serde_json::json!([map])
                && schema["modes"]["mode_1"]["effects"] == serde_json::json!([{
                    "actor":"$controller","count":5,"op":"offer_optional_whole_hand_redraw","schema_version":1
                }])
        })
        && ctx.has_capability("choice.modal.commander_cast_both")
        && map.get("op").and_then(Value::as_str) == Some("grant_graveyard_spell_set_flashback");
    let target = match map.get("op").and_then(Value::as_str) {
        Some("grant_target_graveyard_flashback") if map.len() == 3 && map.get("card") == Some(&Value::from("$target.0"))
            && matches!(targets, [TargetRequirement::OwnGraveyard { predicate, maximum_mana_value: None }]
                if predicate.zones == [Zone::Graveyard]
                    && predicate.types_any == [CardType::Instant, CardType::Sorcery]) => Some(0),
        Some("grant_graveyard_spell_set_flashback") if map.len() == 2 && targets.is_empty()
            && (ability.target_schema.is_none() || modal_set) => None,
        _ => return Err(fail()),
    };
    if ctx.schema_version < 6 || ctx.has_instruction_children()
        || (!modal_set && (ctx.current_mode.is_some()
            || !matches!(ability.effects.as_slice(), [node] if node.as_object() == Some(map))))
        || map.get("schema_version").and_then(Value::as_u64) != Some(1)
        || !matches!((ability.event.as_str(), ability.active_zone.as_str()),
            ("resolve", "stack") | ("permanent.enter.self" | "spell.cast" | "creature.attacks"
                | "damage.dealt.self" | "combat.damage.player", "battlefield"))
        || !ability.handlers.is_empty()
        || !ctx.has_capability("casting.flashback.fixed_mana")
        || if target.is_some() {
            !ctx.has_capability("casting.flashback.target_graveyard_until_cleanup")
                || !ctx.has_capability("target.revalidate_resolution")
        } else {
            !ctx.has_capability("casting.flashback.graveyard_spell_set_until_cleanup")
        }
    {
        return Err(fail());
    }
    Ok(Operation::GrantCastPermission { grant: CastPermissionGrant::GrantOwnGraveyardFlashback { target } })
}

pub(crate) fn lower_grant_owned_graveyard_turn_play(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    use _np_rules_native::game::artifacts::instruction::CastPermissionGrant;
    let bad = || err("graveyard turn play needs an exact V6 permission, payment and replacement");
    let ability = ctx.current_ability.ok_or_else(bad)?;
    if ctx.schema_version < 6 || !targets.is_empty() || ctx.instruction_child_depth != 0
        || !matches!(ability.effects.as_slice(), [node] if node.as_object() == Some(map))
        || !ability.has_capability("zone.change.destination_replacement")
    {
        return Err(bad());
    }
    let spec = crate::lowering::cast_permissions::graveyard_graveyard_hand_ext::parse_grant_owned_graveyard_turn_play(map)?;
    let exile_instead = ability.has_capability("casting.permission.owned_graveyard_until_cleanup_with_exile");
    let cost = ability.cost_schema.as_ref();
    let grant = match (spec.schema_version, ability.event.as_str(), ability.active_zone.as_str()) {
        (1, "resolve", "stack") if exile_instead && cost.is_none_or(Value::is_null)
            && ability.destination.as_deref() == Some("graveyard") => CastPermissionGrant::OwnedGraveyardTurnWithExile,
        (2, crate::lowering::layouts_extra::EVENT_ROOM_DOOR_UNLOCKED, "battlefield")
            if exile_instead && ability.has_capability("casting.permission.own_room_door_graveyard_cast_with_exile")
                && crate::lowering::layouts_extra::has_checked_room_unlock(ctx)
                    => CastPermissionGrant::OwnedGraveyardCastTurnWithExile,
        (3, "activate", "battlefield") if exile_instead
            && ability.has_capability("casting.permission.activated_self_exile_graveyard_until_cleanup")
            && cost.is_some_and(|c| c["tap_source"] == true && c["exile_source"] == true
                && c["sacrifice_source"] == false) => CastPermissionGrant::OwnedGraveyardTurnWithExile,
        (4, "activate", "battlefield") if !exile_instead
            && ability.has_capability("casting.permission.owned_legendary_graveyard_until_cleanup")
            && cost.and_then(|c| c["choices"].as_array()).is_some_and(|items|
                matches!(items.as_slice(), [term] if term["k"] == "exile_one_from_graveyard"
                    && term["n"].as_u64() == Some(2) && term["z"] == "graveyard"
                    && term["q"]["owner"] == "$actor" && term["q"]["supertypes_all"] == serde_json::json!(["legendary"])))
                => CastPermissionGrant::CurrentOwnedLegendaryGraveyardCards,
        _ => return Err(bad()),
    };
    Ok(Operation::GrantCastPermission { grant })
}

// ---------------------------------------------------------------------------
// 10. (permanent.graveyard.self, battlefield) admission (dist=4, solo=1, ex: Hopeful Vigil)
// ---------------------------------------------------------------------------

/// Already admitted in `lowering/instructions.rs:6284` and `lowering/triggers.rs:163/929`.

pub(crate) fn validate_source_granted_escape_gap(
    handler: &Map<String, Value>,
) -> LoweringResult<()> {
    require_exact_keys(
        handler,
        &[
            "event",
            "exile_other_cards",
            "handler_id",
            "requires_complete_card_program",
            "schema_version",
        ],
        "source_granted_escape",
    )?;
    if require_str(handler, "handler_id", "source_granted_escape")? != GRANTED_ESCAPE_HANDLER_ID {
        return Err(err(
            "source_granted_escape requires handler_id `permission.cast.source-granted-escape.v1`",
        ));
    }
    let _exile = require_positive_u32(handler, "exile_other_cards", "source_granted_escape")?;
    require_u16_eq(handler, "schema_version", 1, "source_granted_escape")?;
    Err(err(
        "Source-granted Escape requires dynamic printed-cost Escape permission support",
    ))
}

// ---------------------------------------------------------------------------
// 12. opponent_land_prefix_to_graveyard (dist=2, solo=2, ex: Mirko Vosk, Mind Drinker)
// ---------------------------------------------------------------------------

#[cfg(test)]
mod turn_play_tests {
    use super::*;
    use crate::lowering::input::{AbilityIR, CardProgram, CardRecord};
    use crate::lowering::instructions::lower_instruction;
    use _np_rules_native::game::artifacts::instruction::CastPermissionGrant;
    use serde_json::json;

    #[test]
    fn graveyard_turn_play_versions_preserve_payment_and_replacement() {
        let record = CardRecord::default();
        let program = CardProgram::default();
        let lower = |ab: &AbilityIR, version| {
            let mut ctx = LoweringContext::new(&record, &program, version);
            ctx.current_ability = Some(ab);
            lower_instruction(&ctx, &ab.effects[0], &[])
        };
        let mut ab = AbilityIR {
            event: "resolve".into(), active_zone:"stack".into(), destination:Some("graveyard".into()),
            effects: vec![json!({"op":"grant_owned_graveyard_turn_play","player":"$controller","schema_version":1})],
            capability_dependencies: vec!["zone.change.destination_replacement".into(),
                "casting.permission.owned_graveyard_until_cleanup_with_exile".into()],
            ..Default::default()
        };
        assert!(matches!(lower(&ab,6), Ok(Operation::GrantCastPermission {
            grant: CastPermissionGrant::OwnedGraveyardTurnWithExile })));
        assert!(lower(&ab,5).is_err());
        ab.effects[0]["schema_version"] = json!(2);
        assert!(lower(&ab,6).is_err());
        ab.effects[0]["schema_version"] = json!(3);
        ab.event = "activate".into();
        ab.active_zone = "battlefield".into();
        ab.destination = None;
        ab.capability_dependencies.push("casting.permission.activated_self_exile_graveyard_until_cleanup".into());
        assert!(lower(&ab,6).is_err());
        ab.cost_schema = Some(json!({"tap_source":true,"exile_source":true,"sacrifice_source":false}));
        assert!(lower(&ab,6).is_ok());
        ab.effects[0]["schema_version"] = json!(4);
        ab.capability_dependencies = vec!["zone.change.destination_replacement".into(),
            "casting.permission.owned_legendary_graveyard_until_cleanup".into()];
        ab.cost_schema = Some(json!({"choices":[{"k":"exile_one_from_graveyard","n":2,"z":"graveyard",
            "q":{"owner":"$actor","supertypes_all":["legendary"]}}]}));
        assert!(matches!(lower(&ab,6), Ok(Operation::GrantCastPermission {
            grant: CastPermissionGrant::CurrentOwnedLegendaryGraveyardCards })));
        ab.cost_schema.as_mut().unwrap()["choices"][0]["n"] = json!(1);
        assert!(lower(&ab,6).is_err());
    }
}
