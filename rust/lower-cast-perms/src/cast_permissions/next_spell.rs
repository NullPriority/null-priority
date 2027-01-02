//! Extended `grant_cast_permission`, `grant_cast_cascade`, and
//! `grant_next_spell_payment` lowering handlers.

use serde_json::{Map, Value};

use np_card_program::artifacts::action_targets::TargetRequirement;
use np_card_program::artifacts::instruction::{
    CastPermissionGrant, LinkedDeathCastPhase, Operation, TemporaryCastTimingScope,
};
use np_card_program::artifacts::TokenDefinition;

use np_lowering_input::context::{LoweringContext, LoweringResult, as_u16, err, str_field};

/// Callback type wrapping `control_stack_turns::outcome::require_admitted_source_frame`.
pub type RequireAdmittedSourceFrameFn<'a> =
    &'a dyn Fn(&LoweringContext<'_>, bool, bool) -> LoweringResult<()>;

fn require_exact_keys(map: &Map<String, Value>, expected: &[&str]) -> LoweringResult<()> {
    for key in map.keys() {
        if !expected.contains(&key.as_str()) {
            return Err(err(format!("unexpected field `{key}`")));
        }
    }
    for key in expected {
        if !map.contains_key(*key) {
            return Err(err(format!("missing required field `{key}`")));
        }
    }
    Ok(())
}


/// Extended `grant_cast_permission` handler.
///
/// Lowers the existing closed shape (`additional_land_plays == 1`) directly to
/// `Operation::AdditionalLandPlay` (admitted at schema v6 in
/// `effects/admission.rs` and executed in `effects.rs`). Allows any admitted
/// resolving source frame (stack spell, v6 battlefield occurrence, or v6
/// battlefield activation) and sibling-targeted abilities since
/// `Operation::AdditionalLandPlay` itself binds no target slot.
/// All other corpus shapes fail closed with exact missing-variant diagnostics.
pub fn lower_grant_cast_permission_extended(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
    require_admitted_source_frame: RequireAdmittedSourceFrameFn<'_>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 6 {
        return Err(err("grant_cast_permission requires schema_version >= 6"));
    }
    if str_field(map, "op") != Some("grant_cast_permission") {
        return Err(err("expected op `grant_cast_permission`"));
    }
    if map.contains_key("additional_land_plays") {
        require_exact_keys(
            map,
            &["op", "additional_land_plays", "player", "schema_version"],
        )?;
        if require_admitted_source_frame(ctx, true, true).is_err()
            || map.get("additional_land_plays").and_then(as_u16) != Some(1)
            || str_field(map, "player") != Some("$controller")
            || map.get("schema_version").and_then(as_u16) != Some(1)
            || !ctx.has_capability("land.play.additional.turn_duration")
        {
            return Err(err(
                "additional_land_play lacks exact controller and turn-duration authority",
            ));
        }
        return Ok(Operation::AdditionalLandPlay);
    }

    if map.contains_key("temporary_cast_timing") {
        if !targets.is_empty() || str_field(map, "player") != Some("$controller") {
            return Err(err(
                "temporary_cast_timing requires untargeted `$controller` scope",
            ));
        }
        let version = map
            .get("schema_version")
            .and_then(as_u16)
            .ok_or_else(|| err("temporary_cast_timing requires integer schema_version"))?;
        let raw_scope = str_field(map, "temporary_cast_timing")
            .ok_or_else(|| err("temporary_cast_timing requires string scope"))?;
        let scope = match raw_scope {
            "spells" => TemporaryCastTimingScope::Spells,
            "creature_spells" => TemporaryCastTimingScope::CreatureSpells,
            "sorcery_spells" => TemporaryCastTimingScope::SorcerySpells,
            "next_sorcery" => TemporaryCastTimingScope::NextSorcery,
            "next_creature_card" => TemporaryCastTimingScope::NextCreatureCard,
            "next_chosen_type" => TemporaryCastTimingScope::NextChosenType,
            other => {
                return Err(err(format!(
                    "unsupported temporary_cast_timing scope `{other}`"
                )));
            }
        };
        if !ctx.has_capability("timing.cast.temporary_controller_permission") {
            return Err(err(
                "temporary_cast_timing lacks `timing.cast.temporary_controller_permission`",
            ));
        }
        let until_controller_next_turn = match version {
            1 => {
                require_exact_keys(
                    map,
                    &["op", "player", "schema_version", "temporary_cast_timing"],
                )?;
                if scope == TemporaryCastTimingScope::NextChosenType {
                    return Err(err(
                        "next_chosen_type temporary_cast_timing requires schema_version 3",
                    ));
                }
                if scope == TemporaryCastTimingScope::NextCreatureCard
                    && !ctx.has_capability("timing.play.next_creature_card")
                {
                    return Err(err(
                        "next_creature_card lacks `timing.play.next_creature_card`",
                    ));
                }
                false
            }
            2 => {
                require_exact_keys(
                    map,
                    &["op", "player", "schema_version", "temporary_cast_timing"],
                )?;
                if scope != TemporaryCastTimingScope::SorcerySpells
                    || !ctx.has_capability("continuous.resolution.until_controller_next_turn")
                    || !ctx.has_capability("timing.cast.sorcery_until_controller_next_turn")
                {
                    return Err(err(
                        "v2 temporary_cast_timing requires sorcery_spells and next-turn capabilities",
                    ));
                }
                true
            }
            3 => {
                require_exact_keys(
                    map,
                    &[
                        "op",
                        "player",
                        "predicate",
                        "schema_version",
                        "temporary_cast_timing",
                    ],
                )?;
                if scope != TemporaryCastTimingScope::NextChosenType
                    || str_field(map, "predicate") != Some("source_chosen_creature_type")
                    || !ctx.has_capability("zone.entry.public_designation")
                {
                    return Err(err(
                        "v3 temporary_cast_timing requires next_chosen_type and source_chosen_creature_type",
                    ));
                }
                false
            }
            other => {
                return Err(err(format!(
                    "unsupported temporary_cast_timing schema_version `{other}`"
                )));
            }
        };
        if require_admitted_source_frame(ctx, true, true).is_err() {
            return Err(err("temporary_cast_timing lacks admitted source frame"));
        }
        return Ok(Operation::GrantCastPermission {
            grant: CastPermissionGrant::TemporaryTiming {
                scope,
                until_controller_next_turn,
            },
        });
    }

    if map.contains_key("one_owned_graveyard_creature_cast") {
        require_exact_keys(map, &["op", "one_owned_graveyard_creature_cast", "player"])?;
        if !targets.is_empty()
            || map
                .get("one_owned_graveyard_creature_cast")
                .and_then(as_u16)
                != Some(1)
            || str_field(map, "player") != Some("$controller")
            || !ctx.has_capability("casting.permission.resolved_one_owned_graveyard_creature")
            || require_admitted_source_frame(ctx, false, true).is_err()
        {
            return Err(err(
                "one_owned_graveyard_creature_cast lacks exact controller, capability, or source frame",
            ));
        }
        return Ok(Operation::GrantCastPermission {
            grant: CastPermissionGrant::OneOwnedGraveyardCreature,
        });
    }

    if map.contains_key("artifact_graveyard_cast_version") {
        require_exact_keys(
            map,
            &[
                "artifact_graveyard_cast_version",
                "card",
                "op",
                "owned_only",
                "source",
                "types_any",
                "zone",
            ],
        )?;
        let version = map
            .get("artifact_graveyard_cast_version")
            .and_then(as_u16)
            .ok_or_else(|| err("artifact_graveyard_cast_version must be an integer"))?;
        let expected_type = match version {
            1 => "Artifact",
            2 => "Creature",
            other => {
                return Err(err(format!(
                    "unsupported artifact_graveyard_cast_version `{other}`"
                )));
            }
        };
        let types_ok = map
            .get("types_any")
            .and_then(Value::as_array)
            .is_some_and(|arr| {
                arr.len() == 1 && arr[0].as_str() == Some(expected_type)
            });
        let target_ok = matches!(targets, [TargetRequirement::OwnGraveyard { .. }]);
        if !target_ok
            || !types_ok
            || str_field(map, "card") != Some("$target.0")
            || str_field(map, "source") != Some("$source")
            || str_field(map, "zone") != Some("graveyard")
            || map.get("owned_only").and_then(Value::as_bool) != Some(true)
            || !ctx.has_capability("casting.permission.activated_artifact_graveyard")
            || require_admitted_source_frame(ctx, false, true).is_err()
        {
            return Err(err(
                "artifact_graveyard_cast_version lacks exact owned graveyard card target or capability",
            ));
        }
        // The turn grant is removed at casting, but no consumed graveyard
        // permission is retained on the stack. A printed-price cast cannot
        // prove this authority on restore from the spell announcement alone.
        return Err(err(
            "targeted graveyard casting requires a consumed grant receipt for stack validation",
        ));
    }

    if map.contains_key("library_top_life_play_turn") {
        require_exact_keys(
            map,
            &["library_top_life_play_turn", "op", "player", "schema_version"],
        )?;
        let frame_ok = require_admitted_source_frame(ctx, true, false).is_ok()
            || ctx
                .current_ability
                .is_some_and(|ab| ab.event == "creature.attacks" && ab.active_zone == "battlefield");
        if !targets.is_empty()
            || map.get("library_top_life_play_turn").and_then(as_u16) != Some(1)
            || map.get("schema_version").and_then(as_u16) != Some(1)
            || str_field(map, "player") != Some("$controller")
            || !ctx.has_capability("library.action.top.static")
            || !ctx.has_capability("library.action.top.mana_value_life")
            || !ctx.has_capability("library.visibility.top.static")
            || !frame_ok
        {
            return Err(err(
                "library_top_life_play_turn lacks exact controller, capabilities, or source frame",
            ));
        }
        // A top-library life payment is not a consumed exile permission.
        // The current WithoutManaCost receipt requires the latter.
        return Err(err("top-library casting for life needs a dedicated payment receipt"));
    }

    if map.contains_key("controlled_subtype_death_cast") {
        require_exact_keys(
            map,
            &[
                "binding_id",
                "controlled_subtype_death_cast",
                "op",
                "player",
                "schema_version",
            ],
        )?;
        if !targets.is_empty()
            || str_field(map, "player") != Some("$controller")
            || map.get("schema_version").and_then(as_u16) != Some(1)
            || !ctx.has_capability("casting.permission.resolved_one_linked_exile_creature")
        {
            return Err(err(
                "controlled_subtype_death_cast lacks exact controller or capability",
            ));
        }
        let binding_id = str_field(map, "binding_id")
            .ok_or_else(|| err("controlled_subtype_death_cast requires string binding_id"))?;
        if binding_id.trim().is_empty() || binding_id.trim() != binding_id {
            return Err(err(
                "controlled_subtype_death_cast binding_id must be non-empty and trimmed",
            ));
        }
        let phase = match str_field(map, "controlled_subtype_death_cast") {
            Some("exile") => {
                if ctx.current_ability.map(|ab| ab.event.as_str()) != Some("creature.dies") {
                    return Err(err(
                        "controlled_subtype_death_cast exile phase requires creature.dies trigger",
                    ));
                }
                LinkedDeathCastPhase::Exile
            }
            Some("grant") => {
                if require_admitted_source_frame(ctx, false, true).is_err() {
                    return Err(err(
                        "controlled_subtype_death_cast grant phase requires battlefield activation",
                    ));
                }
                // A link is consumed after the cast. It currently leaves no
                // retained origin proof on the spell for continuation checks.
                return Err(err("linked exile casting needs a consumed link receipt"));
            }
            other => {
                return Err(err(format!(
                    "unsupported controlled_subtype_death_cast phase `{other:?}`"
                )));
            }
        };
        return Ok(Operation::GrantCastPermission {
            grant: CastPermissionGrant::LinkedSubtypeDeathCast {
                binding_id: binding_id.to_owned(),
                phase,
            },
        });
    }

    let shape = if map.contains_key("loyalty_graveyard_cast") {
        "loyalty_graveyard_cast"
    } else {
        "unknown"
    };

    Err(err(format!(
        "unsupported grant_cast_permission instruction shape (`{shape}`): no matching Operation variant"
    )))
}


fn closed_cast_grant_source(ctx: &LoweringContext<'_>, map: &Map<String, Value>) -> bool {
    ctx.current_instruction_index == Some(0)
        && !ctx.has_instruction_children()
        && ctx.current_ability.is_some_and(|ability|
            ability.active_zone == "battlefield" && ability.target_schema.is_none()
                && ability.modes.is_empty() && ability.destination.is_none()
                && ability.effects.as_slice() == [Value::Object(map.clone())])
}

/// Lower the supported temporary Cascade scopes on their exact resolving body.
pub fn lower_grant_cast_cascade(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 6 {
        return Err(err("grant_cast_cascade requires schema_version >= 6"));
    }
    if !targets.is_empty() {
        return Err(err("grant_cast_cascade does not accept targets"));
    }
    require_exact_keys(map, &["op", "player", "schema_version", "scopes"])?;
    if str_field(map, "op") != Some("grant_cast_cascade") {
        return Err(err("expected op `grant_cast_cascade`"));
    }
    if str_field(map, "player") != Some("$controller") {
        return Err(err("grant_cast_cascade requires `player: \"$controller\"`"));
    }
    if map.get("schema_version").and_then(as_u16) != Some(1) {
        return Err(err("grant_cast_cascade requires `schema_version: 1`"));
    }
    use np_card_program::artifacts::instruction::CastBenefit::*;
    use serde_json::json;

    if !closed_cast_grant_source(ctx, map)
        || !ctx.has_capability("casting.ability.temporary_cascade_grant")
        || !ctx.has_capability("trigger.keyword.cascade")
    {
        return Err(err("grant_cast_cascade requires the trusted single resolving effect"));
    }
    let ability = ctx.current_ability.ok_or_else(|| err("grant_cast_cascade lacks a source"))?;
    let scopes = map.get("scopes").and_then(Value::as_array)
        .ok_or_else(|| err("grant_cast_cascade requires an ordered scope array"))?;
    let benefit = match (ability.event.as_str(), scopes.as_slice()) {
        ("activate", [single]) if single == "creature" => vec![CreatureCascade],
        ("activate", [single]) if single == "noncreature" => vec![NoncreatureCascade],
        ("creature.attacks", [instant, sorcery]) if instant == "instant" && sorcery == "sorcery"
            && ability.event_condition.as_ref() == Some(&json!({
                "field":"card","op":"eq","value":"$source.ref"
            })) => vec![InstantCascade, SorceryCascade],
        ("damage.dealt.self", [single]) if single == "hand_this_turn"
            && ability.event_condition.as_ref() == Some(&json!({"all":[
                {"field":"target_kind","op":"eq","value":"player"},
                {"field":"combat","op":"truthy","value":true},
                {"field":"source_logical_object_id","op":"eq","value":"$source.logical_object_id"}
            ]})) => vec![HandCascadeThisTurn],
        _ => return Err(err("grant_cast_cascade scope differs from its typed resolving source")),
    };
    Ok(Operation::GrantCastBenefits { benefits: benefit })
}

// ---------------------------------------------------------------------------
// Packet item #19: `grant_next_spell_payment`
// ---------------------------------------------------------------------------

/// Lower the one-shot Improvise grant on an exact activated stack body.
pub fn lower_grant_next_spell_payment(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 6 {
        return Err(err("grant_next_spell_payment requires schema_version >= 6"));
    }
    if !targets.is_empty() {
        return Err(err("grant_next_spell_payment does not accept targets"));
    }
    require_exact_keys(map, &["op", "kind", "player", "schema_version"])?;
    if str_field(map, "op") != Some("grant_next_spell_payment") {
        return Err(err("expected op `grant_next_spell_payment`"));
    }
    if str_field(map, "player") != Some("$controller") {
        return Err(err(
            "grant_next_spell_payment requires `player: \"$controller\"`",
        ));
    }
    if map.get("schema_version").and_then(as_u16) != Some(1) {
        return Err(err("grant_next_spell_payment requires `schema_version: 1`"));
    }
    let kind = str_field(map, "kind")
        .ok_or_else(|| err("grant_next_spell_payment requires string `kind`"))?;
    if kind == "improvise" && closed_cast_grant_source(ctx, map)
        && ctx.current_ability.is_some_and(|ability| ability.event == "activate")
        && ctx.has_capability("casting.payment.improvise")
        && ctx.has_capability("casting.payment.next_spell_grant")
    {
        return Ok(Operation::GrantCastBenefits {
            benefits: vec![np_card_program::artifacts::instruction::CastBenefit::Improvise],
        });
    }
    Err(err(format!(
        "grant_next_spell_payment (kind=`{kind}`) lacks its exact executable payment declaration"
    )))
}


#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    use np_lowering_input::input::{AbilityIR, CardProgram, CardRecord};

    fn test_require_admitted_source_frame(
        ctx: &LoweringContext<'_>,
        _allow_self_entry: bool,
        allow_activated: bool,
    ) -> LoweringResult<()> {
        let ab = ctx
            .current_ability
            .ok_or_else(|| err("missing current_ability"))?;
        if (ab.event == "resolve" && ab.active_zone == "stack")
            || (allow_activated && ab.event == "activate" && ab.active_zone == "battlefield")
            || (ab.active_zone == "battlefield"
                && ab.has_coverage("current_ability_fragment_required"))
        {
            Ok(())
        } else {
            Err(err("unadmitted source frame"))
        }
    }

    fn lower_grant_cast_permission_extended(
        ctx: &LoweringContext<'_>,
        map: &Map<String, Value>,
        targets: &[TargetRequirement],
        derivatives: &mut Vec<TokenDefinition>,
    ) -> LoweringResult<Operation> {
        super::lower_grant_cast_permission_extended(
            ctx,
            map,
            targets,
            derivatives,
            &test_require_admitted_source_frame,
        )
    }

    fn parse_obj(value: Value) -> Map<String, Value> {
        value.as_object().expect("json object").clone()
    }

    fn make_ability(
        event: &str,
        active_zone: &str,
        coverage: &[&str],
        capabilities: &[&str],
    ) -> AbilityIR {
        serde_json::from_value(json!({
            "ability_id": "ab1",
            "key": "test:ab1",
            "event": event,
            "active_zone": active_zone,
            "coverage": coverage,
            "capability_dependencies": capabilities,
            "effects": []
        }))
        .expect("minimal AbilityIR")
    }

    fn make_record_and_program() -> (CardRecord, CardProgram) {
        let record: CardRecord = serde_json::from_value(json!({
            "oracle_id": "00000000-0000-0000-0000-000000000000",
            "name": "Synthetic Test Card",
            "faces": []
        }))
        .expect("minimal CardRecord");
        let program: CardProgram = serde_json::from_value(json!({
            "faces": [{
                "face_id": "front",
                "name": "Synthetic Test Card",
                "type_line": "Sorcery"
            }],
            "abilities": []
        }))
        .expect("minimal CardProgram");
        (record, program)
    }

    #[test]
    fn turn_cast_grants_without_committed_price_or_link_fail_closed() {
        let (record, program) = make_record_and_program();
        let mut ctx = LoweringContext::new(&record, &program, 6);
        let attack = make_ability("creature.attacks", "battlefield", &[], &[
            "library.action.top.static", "library.action.top.mana_value_life",
            "library.visibility.top.static",
        ]);
        let activation = make_ability("activate", "battlefield", &[],
            &["casting.permission.resolved_one_linked_exile_creature"]);
        let death = make_ability("creature.dies", "battlefield", &[],
            &["casting.permission.resolved_one_linked_exile_creature"]);
        ctx.current_ability = Some(&attack);
        let top = parse_obj(json!({"op":"grant_cast_permission","player":"$controller",
            "schema_version":1,"library_top_life_play_turn":1}));
        let err = lower_grant_cast_permission_extended(&ctx, &top, &[], &mut Vec::new()).unwrap_err();
        assert!(err.message.contains("dedicated payment receipt"));
        let mut link = parse_obj(json!({"op":"grant_cast_permission","player":"$controller",
            "schema_version":1,"binding_id":"death-link","controlled_subtype_death_cast":"grant"}));
        ctx.current_ability = Some(&activation);
        let err = lower_grant_cast_permission_extended(&ctx, &link, &[], &mut Vec::new()).unwrap_err();
        assert!(err.message.contains("consumed link receipt"));
        link.insert("controlled_subtype_death_cast".into(), json!("exile"));
        ctx.current_ability = Some(&death);
        assert!(matches!(
            lower_grant_cast_permission_extended(&ctx, &link, &[], &mut Vec::new()).unwrap(),
            Operation::GrantCastPermission {
                grant: CastPermissionGrant::LinkedSubtypeDeathCast {
                    phase: LinkedDeathCastPhase::Exile, ..
                }
            }
        ));
    }

    #[test]
    fn additional_land_play_accepts_exact_envelope_and_rejects_adjacent() {
        let (record, program) = make_record_and_program();
        let ab = make_ability(
            "resolve",
            "stack",
            &[],
            &["land.play.additional.turn_duration"],
        );
        let mut ctx = LoweringContext::new(&record, &program, 6);
        ctx.current_ability = Some(&ab);
        let mut derivs = Vec::new();

        let ok_map = parse_obj(json!({
            "op": "grant_cast_permission",
            "additional_land_plays": 1,
            "player": "$controller",
            "schema_version": 1
        }));
        assert_eq!(
            lower_grant_cast_permission_extended(&ctx, &ok_map, &[], &mut derivs).unwrap(),
            Operation::AdditionalLandPlay
        );

        // Enter the Unknown shape: sibling target present, Operation::AdditionalLandPlay binds none
        assert_eq!(
            lower_grant_cast_permission_extended(
                &ctx,
                &ok_map,
                &[TargetRequirement::OpponentPlayer],
                &mut derivs,
            )
            .unwrap(),
            Operation::AdditionalLandPlay
        );

        // Sword of Forge and Frontier shape: v6 battlefield damage.dealt trigger
        let dmg_ab = make_ability(
            "damage.dealt",
            "battlefield",
            &["current_ability_fragment_required"],
            &["land.play.additional.turn_duration"],
        );
        let mut dmg_ctx = LoweringContext::new(&record, &program, 6);
        dmg_ctx.current_ability = Some(&dmg_ab);
        assert_eq!(
            lower_grant_cast_permission_extended(&dmg_ctx, &ok_map, &[], &mut derivs).unwrap(),
            Operation::AdditionalLandPlay
        );

        // Hearthhull, the Worldseed shape: v6 battlefield activate
        let act_ab = make_ability(
            "activate",
            "battlefield",
            &[],
            &["land.play.additional.turn_duration"],
        );
        let mut act_ctx = LoweringContext::new(&record, &program, 6);
        act_ctx.current_ability = Some(&act_ab);
        assert_eq!(
            lower_grant_cast_permission_extended(&act_ctx, &ok_map, &[], &mut derivs).unwrap(),
            Operation::AdditionalLandPlay
        );

        // Adjacent reject: wrong additional_land_plays count (including Summer Bloom == 3)
        let bad_count = parse_obj(json!({
            "op": "grant_cast_permission",
            "additional_land_plays": 2,
            "player": "$controller",
            "schema_version": 1
        }));
        assert!(lower_grant_cast_permission_extended(&ctx, &bad_count, &[], &mut derivs).is_err());

        let summer_bloom = parse_obj(json!({
            "op": "grant_cast_permission",
            "additional_land_plays": 3,
            "player": "$controller",
            "schema_version": 1
        }));
        assert!(
            lower_grant_cast_permission_extended(&ctx, &summer_bloom, &[], &mut derivs).is_err()
        );

        // Adjacent reject: missing land.play.additional.turn_duration capability
        let no_cap_ab = make_ability("resolve", "stack", &[], &[]);
        let mut no_cap_ctx = LoweringContext::new(&record, &program, 6);
        no_cap_ctx.current_ability = Some(&no_cap_ab);
        assert!(
            lower_grant_cast_permission_extended(&no_cap_ctx, &ok_map, &[], &mut derivs).is_err()
        );

        // Lowering: Chainer, Nightmare Adept (one_owned_graveyard_creature_cast)
        let chainer_ab = make_ability(
            "activate",
            "battlefield",
            &[],
            &["casting.permission.resolved_one_owned_graveyard_creature"],
        );
        let mut chainer_ctx = LoweringContext::new(&record, &program, 6);
        chainer_ctx.current_ability = Some(&chainer_ab);
        let chainer = parse_obj(json!({
            "op": "grant_cast_permission",
            "one_owned_graveyard_creature_cast": 1,
            "player": "$controller"
        }));
        assert_eq!(
            lower_grant_cast_permission_extended(&chainer_ctx, &chainer, &[], &mut derivs).unwrap(),
            Operation::GrantCastPermission {
                grant: CastPermissionGrant::OneOwnedGraveyardCreature,
            }
        );

        // Adjacent reject: unsupported loyalty_graveyard_cast fails closed
        let loyalty_gy = parse_obj(json!({
            "op": "grant_cast_permission",
            "loyalty_graveyard_cast": 1,
            "player": "$controller"
        }));
        let err =
            lower_grant_cast_permission_extended(&ctx, &loyalty_gy, &[], &mut derivs).unwrap_err();
        assert!(err.message.contains("loyalty_graveyard_cast"));
    }

    #[test]
    fn targeted_graveyard_cast_requires_retained_grant_authority() {
        use np_card_program::artifacts::{CardType, ObjectPredicate};
        use np_game_types::object::Zone;
        let (record, program) = make_record_and_program();
        let ability = make_ability("activate", "battlefield", &[],
            &["casting.permission.activated_artifact_graveyard"]);
        let mut ctx = LoweringContext::new(&record, &program, 6);
        ctx.current_ability = Some(&ability);
        for (version, label, card_type) in [
            (1, "Artifact", CardType::Artifact), (2, "Creature", CardType::Creature),
        ] {
            let target = TargetRequirement::OwnGraveyard {
                predicate: ObjectPredicate {
                    zones: vec![Zone::Graveyard], types_any: vec![card_type],
                    ..ObjectPredicate::default()
                },
                maximum_mana_value: None,
            };
            let node = parse_obj(json!({
                "op":"grant_cast_permission", "artifact_graveyard_cast_version":version,
                "card":"$target.0","source":"$source","zone":"graveyard",
                "owned_only":true,"types_any":[label]
            }));
            let error = lower_grant_cast_permission_extended(
                &ctx, &node, &[target], &mut Vec::new(),
            ).unwrap_err();
            assert!(error.message.contains("consumed grant receipt"));
            let malformed = lower_grant_cast_permission_extended(
                &ctx, &node, &[TargetRequirement::Creature], &mut Vec::new(),
            ).unwrap_err();
            assert!(malformed.message.contains("exact owned graveyard card target"));
        }
    }

    #[test]
    fn next_spell_payment_cannot_become_a_permanent_discount_or_free_cast() {
        let (record, program) = make_record_and_program();
        for (event,kind,cap) in [
            ("activate","improvise","casting.payment.improvise"),
            ("activate","convoke","casting.payment.convoke"),
            ("creature.attacks","convoke","casting.payment.convoke"),
        ] {
            let ability = make_ability(event,"battlefield",&[],&[cap,"casting.payment.next_spell_grant"]);
            let mut ctx=LoweringContext::new(&record,&program,6);
            ctx.current_ability=Some(&ability);
            let mut grant=parse_obj(json!({
                "op":"grant_next_spell_payment","player":"$controller","kind":kind,"schema_version":1
            }));
            let mut derivatives=vec![];
            let rejected=lower_grant_next_spell_payment(&ctx,&grant,&[],&mut derivatives).unwrap_err();
            assert!(rejected.message.contains(kind));
            grant.insert("player".into(),json!("$opponent"));
            assert!(lower_grant_next_spell_payment(&ctx,&grant,&[],&mut derivatives).is_err());
            assert!(derivatives.is_empty());
        }
    }

    #[test]
    fn temporary_cast_grants_lower_only_exact_single_source_and_scope() {
        use np_card_program::artifacts::instruction::CastBenefit;
        let (record, program) = make_record_and_program();
        let cascade = json!({"op":"grant_cast_cascade","player":"$controller",
            "schema_version":1,"scopes":["noncreature"]});
        let mut source = make_ability("activate","battlefield",&[],&[
            "casting.ability.temporary_cascade_grant", "trigger.keyword.cascade",
        ]);
        source.effects = vec![cascade.clone()];
        let mut ctx = LoweringContext::new(&record,&program,6).for_instruction(0);
        ctx.current_ability = Some(&source);
        let mut derivatives = vec![];
        assert!(matches!(lower_grant_cast_cascade(&ctx,cascade.as_object().unwrap(),&[],&mut derivatives),
            Ok(Operation::GrantCastBenefits { benefits }) if benefits == [CastBenefit::NoncreatureCascade]));
        assert!(lower_grant_cast_cascade(&ctx.for_instruction(1),cascade.as_object().unwrap(),&[],&mut derivatives).is_err());
        let mut wrong = cascade.clone();
        wrong["scopes"] = json!(["noncreature","creature"]);
        assert!(lower_grant_cast_cascade(&ctx,wrong.as_object().unwrap(),&[],&mut derivatives).is_err());

        let payment = json!({"op":"grant_next_spell_payment","player":"$controller",
            "schema_version":1,"kind":"improvise"});
        let mut source = make_ability("activate","battlefield",&[],&[
            "casting.payment.improvise", "casting.payment.next_spell_grant",
        ]);
        source.effects = vec![payment.clone()];
        ctx.current_ability = Some(&source);
        assert!(matches!(lower_grant_next_spell_payment(&ctx,payment.as_object().unwrap(),&[],&mut derivatives),
            Ok(Operation::GrantCastBenefits { benefits }) if benefits == [CastBenefit::Improvise]));
        let mut wrong = payment.clone();
        wrong["player"] = json!("$opponent");
        assert!(lower_grant_next_spell_payment(&ctx,wrong.as_object().unwrap(),&[],&mut derivatives).is_err());
    }

    #[test]
    fn next_spell_handlers_validate_and_report_missing_variants() {
        let (record, program) = make_record_and_program();
        let ab = make_ability("activate", "battlefield", &[], &[]);
        let mut ctx = LoweringContext::new(&record, &program, 6);
        ctx.current_ability = Some(&ab);
        let mut derivs = Vec::new();


        let cascade = parse_obj(json!({
            "op": "grant_cast_cascade",
            "player": "$controller",
            "schema_version": 1,
            "scopes": ["creature"]
        }));
        assert!(
            lower_grant_cast_cascade(&ctx, &cascade, &[], &mut derivs)
                .unwrap_err()
                .message
                .contains("grant_cast_cascade")
        );

        let convoke = parse_obj(json!({
            "op": "grant_next_spell_payment",
            "kind": "convoke",
            "player": "$controller",
            "schema_version": 1
        }));
        assert!(
            lower_grant_next_spell_payment(&ctx, &convoke, &[], &mut derivs)
                .unwrap_err()
                .message
                .contains("convoke")
        );
    }
}
