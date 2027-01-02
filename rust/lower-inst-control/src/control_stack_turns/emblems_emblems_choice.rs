//! `create_compiled_emblem` parsing, definition building, and lowering.
//!
//! Extracted verbatim from `w8_inst_emblems_choice.rs`.

#![allow(dead_code)]

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

use np_card_program::artifacts::TokenDefinition;
use np_card_program::OperationValidateExt;
use np_card_program::artifacts::action_targets::TargetRequirement;
use np_card_program::artifacts::emblem::{CreateEmblemSpec, EmblemDefinition};
use np_card_program::artifacts::instruction::{Operation, RecipientRef};

use np_lowering_input::context::{
    LoweringContext, LoweringError, LoweringResult, exact_keys as has_exact_keys,
    exact_nonempty_str, exact_str, exact_str_list, exact_u16, require_v6_version as require_v6,
};

// ---------------------------------------------------------------------------
// Constants
// ---------------------------------------------------------------------------

pub(crate) const MIN_W8G_SCHEMA_VERSION: u16 = 6;

pub(crate) const OP_CREATE_COMPILED_EMBLEM: &str = "create_compiled_emblem";

pub(crate) const REF_CONTROLLER: &str = "$controller";
pub(crate) const REF_TARGET_0: &str = "$target.0";
pub(crate) const REF_EACH_OPPONENT: &str = "$each_opponent";

const CCE_STANDARD_KEYS: &[&str] = &["controller", "emblem", "op"];
const CCE_OPPONENT_DRAW_LOSS_KEYS: &[&str] = &[
    "controller",
    "emblem",
    "op",
    "opponent_draw_loss_emblem_version",
];
const CCE_EACH_OPPONENT_UPKEEP_DAMAGE_KEYS: &[&str] = &[
    "controller",
    "each_opponent_upkeep_damage_emblem_version",
    "emblem",
    "op",
];
const CCE_EMBLEM_PAYLOAD_KEYS: &[&str] = &["abilities", "oracle_id", "schema_version"];
const CCE_EMBLEM_ABILITY_KEYS: &[&str] = &["capabilities", "event", "kind", "semantic_key", "text"];

// ---------------------------------------------------------------------------
// Shared validation helpers
// ---------------------------------------------------------------------------

#[inline]
fn require_exact_keys(
    map: &Map<String, Value>,
    expected: &[&str],
    label: &str,
) -> LoweringResult<()> {
    if !has_exact_keys(map, expected) {
        let mut actual: Vec<&str> = map.keys().map(String::as_str).collect();
        actual.sort_unstable();
        let mut want = expected.to_vec();
        want.sort_unstable();
        return Err(LoweringError::native(format!(
            "{label}: unexpected key set {actual:?}, expected exact keys {want:?}"
        )));
    }
    Ok(())
}

#[inline]
fn require_field<'a>(
    map: &'a Map<String, Value>,
    key: &str,
    label: &str,
) -> LoweringResult<&'a Value> {
    map.get(key)
        .ok_or_else(|| LoweringError::native(format!("{label}: missing required field `{key}`")))
}

// ---------------------------------------------------------------------------
// 1. `create_compiled_emblem`
// ---------------------------------------------------------------------------

/// Controller recipient for a newly created emblem.
#[derive(Clone, Copy, Debug, Eq, PartialEq, Deserialize, Serialize)]
#[serde(rename_all = "snake_case")]
pub(crate) enum EmblemControllerRef {
    Controller,
    Target0,
    EachOpponent,
}

impl EmblemControllerRef {
    pub(crate) fn parse(raw: &str) -> LoweringResult<Self> {
        match raw {
            REF_CONTROLLER => Ok(Self::Controller),
            REF_TARGET_0 => Ok(Self::Target0),
            REF_EACH_OPPONENT => Ok(Self::EachOpponent),
            other => Err(LoweringError::native(format!(
                "create_compiled_emblem: unsupported controller `{other}`"
            ))),
        }
    }
}

/// Ability kind carried inside a compiled emblem payload.
#[derive(Clone, Copy, Debug, Eq, PartialEq, Deserialize, Serialize)]
#[serde(rename_all = "snake_case")]
pub(crate) enum EmblemAbilityKind {
    Static,
    Triggered,
    Activated,
}

impl EmblemAbilityKind {
    pub(crate) fn parse(raw: &str) -> LoweringResult<Self> {
        match raw {
            "static" => Ok(Self::Static),
            "triggered" => Ok(Self::Triggered),
            "activated" => Ok(Self::Activated),
            other => Err(LoweringError::native(format!(
                "create_compiled_emblem: unsupported emblem ability kind `{other}`"
            ))),
        }
    }
}

/// Variant marker on `create_compiled_emblem` outer instruction envelope.
#[derive(Clone, Copy, Debug, Eq, PartialEq, Deserialize, Serialize)]
#[serde(rename_all = "snake_case")]
pub(crate) enum CompiledEmblemVariant {
    Standard,
    OpponentDrawLoss { version: u16 },
    EachOpponentUpkeepDamage { version: u16 },
}

/// Single compiled ability descriptor inside an emblem payload.
#[derive(Clone, Debug, Eq, PartialEq, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct CompiledEmblemAbilitySpec {
    pub(crate) capabilities: Vec<String>,
    pub(crate) event: String,
    pub(crate) kind: EmblemAbilityKind,
    pub(crate) semantic_key: String,
    pub(crate) text: String,
}

/// Inner `emblem` object (exact keys: `abilities`, `oracle_id`, `schema_version`).
#[derive(Clone, Debug, Eq, PartialEq, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct CompiledEmblemPayloadSpec {
    pub(crate) abilities: Vec<CompiledEmblemAbilitySpec>,
    pub(crate) oracle_id: String,
    pub(crate) schema_version: u16,
}

/// Strict typed specification for `op: "create_compiled_emblem"`.
#[derive(Clone, Debug, Eq, PartialEq, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct CreateCompiledEmblemSpec {
    pub(crate) controller: EmblemControllerRef,
    pub(crate) variant: CompiledEmblemVariant,
    pub(crate) emblem: CompiledEmblemPayloadSpec,
}

impl CreateCompiledEmblemSpec {
    pub(crate) fn missing_variant_diagnostic(&self) -> &'static str {
        "unsupported effect instruction opcode `create_compiled_emblem`: Operation::CreateEmblem and emblem catalog admission are not yet wired"
    }
}

/// Parse and strictly validate a `create_compiled_emblem` instruction node.
pub(crate) fn parse_create_compiled_emblem(
    schema_version: u16,
    map: &Map<String, Value>,
) -> LoweringResult<CreateCompiledEmblemSpec> {
    require_v6(schema_version, OP_CREATE_COMPILED_EMBLEM)?;
    if exact_str(
        require_field(map, "op", OP_CREATE_COMPILED_EMBLEM)?,
        "create_compiled_emblem.op",
    )? != OP_CREATE_COMPILED_EMBLEM
    {
        return Err(LoweringError::native(
            "expected op `create_compiled_emblem`",
        ));
    }

    let variant = if map.contains_key("opponent_draw_loss_emblem_version") {
        require_exact_keys(map, CCE_OPPONENT_DRAW_LOSS_KEYS, OP_CREATE_COMPILED_EMBLEM)?;
        let version = exact_u16(
            require_field(
                map,
                "opponent_draw_loss_emblem_version",
                OP_CREATE_COMPILED_EMBLEM,
            )?,
            "create_compiled_emblem.opponent_draw_loss_emblem_version",
        )?;
        if version != 1 {
            return Err(LoweringError::native(format!(
                "create_compiled_emblem: unsupported opponent_draw_loss_emblem_version {version}"
            )));
        }
        CompiledEmblemVariant::OpponentDrawLoss { version }
    } else if map.contains_key("each_opponent_upkeep_damage_emblem_version") {
        require_exact_keys(
            map,
            CCE_EACH_OPPONENT_UPKEEP_DAMAGE_KEYS,
            OP_CREATE_COMPILED_EMBLEM,
        )?;
        let version = exact_u16(
            require_field(
                map,
                "each_opponent_upkeep_damage_emblem_version",
                OP_CREATE_COMPILED_EMBLEM,
            )?,
            "create_compiled_emblem.each_opponent_upkeep_damage_emblem_version",
        )?;
        if version != 1 {
            return Err(LoweringError::native(format!(
                "create_compiled_emblem: unsupported each_opponent_upkeep_damage_emblem_version {version}"
            )));
        }
        CompiledEmblemVariant::EachOpponentUpkeepDamage { version }
    } else {
        require_exact_keys(map, CCE_STANDARD_KEYS, OP_CREATE_COMPILED_EMBLEM)?;
        CompiledEmblemVariant::Standard
    };

    let controller = EmblemControllerRef::parse(exact_str(
        require_field(map, "controller", OP_CREATE_COMPILED_EMBLEM)?,
        "create_compiled_emblem.controller",
    )?)?;

    match (variant, controller) {
        (CompiledEmblemVariant::Standard, EmblemControllerRef::Controller)
        | (CompiledEmblemVariant::OpponentDrawLoss { .. }, EmblemControllerRef::Target0)
        | (
            CompiledEmblemVariant::EachOpponentUpkeepDamage { .. },
            EmblemControllerRef::EachOpponent,
        ) => {}
        _ => {
            return Err(LoweringError::native(format!(
                "create_compiled_emblem: controller {controller:?} incompatible with variant {variant:?}"
            )));
        }
    }

    let emblem_map = require_field(map, "emblem", OP_CREATE_COMPILED_EMBLEM)?
        .as_object()
        .ok_or_else(|| {
            LoweringError::native("create_compiled_emblem.emblem must be a JSON object")
        })?;
    require_exact_keys(
        emblem_map,
        CCE_EMBLEM_PAYLOAD_KEYS,
        "create_compiled_emblem.emblem",
    )?;
    let emblem_sv = exact_u16(
        require_field(
            emblem_map,
            "schema_version",
            "create_compiled_emblem.emblem",
        )?,
        "create_compiled_emblem.emblem.schema_version",
    )?;
    if emblem_sv != 1 {
        return Err(LoweringError::native(format!(
            "create_compiled_emblem.emblem: expected schema_version 1, got {emblem_sv}"
        )));
    }
    let oracle_id = exact_nonempty_str(
        require_field(emblem_map, "oracle_id", "create_compiled_emblem.emblem")?,
        "create_compiled_emblem.emblem.oracle_id",
    )?
    .to_owned();

    let abilities_arr = require_field(emblem_map, "abilities", "create_compiled_emblem.emblem")?
        .as_array()
        .ok_or_else(|| {
            LoweringError::native("create_compiled_emblem.emblem.abilities must be an array")
        })?;
    if abilities_arr.is_empty() {
        return Err(LoweringError::native(
            "create_compiled_emblem.emblem.abilities must be non-empty",
        ));
    }

    let mut abilities = Vec::with_capacity(abilities_arr.len());
    for (idx, item) in abilities_arr.iter().enumerate() {
        let ab_map = item.as_object().ok_or_else(|| {
            LoweringError::native(format!(
                "create_compiled_emblem.emblem.abilities[{idx}] must be an object"
            ))
        })?;
        require_exact_keys(
            ab_map,
            CCE_EMBLEM_ABILITY_KEYS,
            &format!("create_compiled_emblem.emblem.abilities[{idx}]"),
        )?;
        let capabilities = exact_str_list(
            require_field(ab_map, "capabilities", "emblem ability")?,
            "emblem.ability.capabilities",
        )?
        .into_iter()
        .map(str::to_owned)
        .collect();
        let event = exact_nonempty_str(
            require_field(ab_map, "event", "emblem ability")?,
            "emblem.ability.event",
        )?
        .to_owned();
        let kind = EmblemAbilityKind::parse(exact_str(
            require_field(ab_map, "kind", "emblem ability")?,
            "emblem.ability.kind",
        )?)?;
        let semantic_key = exact_nonempty_str(
            require_field(ab_map, "semantic_key", "emblem ability")?,
            "emblem.ability.semantic_key",
        )?
        .to_owned();
        let text = exact_nonempty_str(
            require_field(ab_map, "text", "emblem ability")?,
            "emblem.ability.text",
        )?
        .to_owned();
        abilities.push(CompiledEmblemAbilitySpec {
            capabilities,
            event,
            kind,
            semantic_key,
            text,
        });
    }

    Ok(CreateCompiledEmblemSpec {
        controller,
        variant,
        emblem: CompiledEmblemPayloadSpec {
            abilities,
            oracle_id,
            schema_version: emblem_sv,
        },
    })
}

/// Build a closed [`EmblemDefinition`] catalog entry from a parsed
/// [`CreateCompiledEmblemSpec`] and its parent source coordinates.
///
/// Reuses `np_card_program::artifacts::emblem::EmblemDefinition` and
/// validates the resulting descriptor before returning.
pub(crate) fn build_emblem_definition(
    spec: &CreateCompiledEmblemSpec,
    parent_card: &str,
    parent_ability: &str,
    definition_sha256: &str,
    name: &str,
) -> LoweringResult<EmblemDefinition> {
    let ability_ids: Vec<String> = spec
        .emblem
        .abilities
        .iter()
        .enumerate()
        .map(|(idx, ab)| format!("{parent_card}:emblem:{}:{idx}", ab.semantic_key))
        .collect();
    let static_only = spec
        .emblem
        .abilities
        .iter()
        .all(|ab| ab.kind == EmblemAbilityKind::Static);
    let definition = EmblemDefinition {
        id: format!("emblem:{}:{}", spec.emblem.oracle_id, parent_ability),
        parent_card: parent_card.to_owned(),
        parent_ability: parent_ability.to_owned(),
        instruction_path: None,
        definition_sha256: definition_sha256.to_owned(),
        name: name.to_owned(),
        ability_ids,
        static_only,
        abilities: Vec::new(),
    };
    np_card_program::validate_emblem_definition(&definition)
        .map_err(|err| LoweringError::native(format!("invalid emblem definition: {err:?}")))?;
    Ok(definition)
}

/// Lower a validated `create_compiled_emblem` instruction into `Operation::CreateEmblem`.
pub(crate) fn lower_create_compiled_emblem(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    let spec = parse_create_compiled_emblem(ctx.schema_version, map)?;
    let recipient = match spec.variant {
        CompiledEmblemVariant::OpponentDrawLoss { .. } => {
            if targets.is_empty() {
                return Err(LoweringError::native(
                    "create_compiled_emblem (`$target.0`) requires a target requirement",
                ));
            }
            RecipientRef::AnnouncedTarget { slot: 0 }
        }
        CompiledEmblemVariant::Standard => {
            if !targets.is_empty() {
                return Err(LoweringError::native(
                    "create_compiled_emblem does not accept targets",
                ));
            }
            RecipientRef::Controller
        }
        CompiledEmblemVariant::EachOpponentUpkeepDamage { .. } => {
            if !targets.is_empty() {
                return Err(LoweringError::native(
                    "create_compiled_emblem does not accept targets",
                ));
            }
            RecipientRef::Opponents
        }
    };
    let emblem_id = match ctx.current_ability {
        Some(ab) if !ab.ability_id.trim().is_empty() => {
            format!("emblem:{}:{}", spec.emblem.oracle_id, ab.ability_id)
        }
        _ => format!("emblem:{}", spec.emblem.oracle_id),
    };
    let op = Operation::CreateEmblem(CreateEmblemSpec {
        emblem_id,
        recipient,
        count: 1,
    });
    op.validate()
        .map_err(|err| LoweringError::native(err.detail))?;
    Ok(op)
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    fn as_map(v: Value) -> Map<String, Value> {
        v.as_object().cloned().expect("expected object")
    }

    #[test]
    fn test_create_compiled_emblem_valid_and_rejects() {
        let std_node = as_map(json!({
            "op": "create_compiled_emblem",
            "controller": "$controller",
            "emblem": {
                "schema_version": 1,
                "oracle_id": "05e6b243-48a6-4a42-bc5f-413441de9c33",
                "abilities": [{
                    "capabilities": ["combat.block.flying", "object.emblem.compiled_abilities"],
                    "event": "characteristics.evaluate",
                    "kind": "static",
                    "semantic_key": "05e6b243:static:granted:1",
                    "text": "Creatures you control get +2/+2 and have flying."
                }]
            }
        }));
        let parsed = parse_create_compiled_emblem(6, &std_node).expect("valid standard emblem");
        assert_eq!(parsed.controller, EmblemControllerRef::Controller);
        assert_eq!(parsed.variant, CompiledEmblemVariant::Standard);
        assert_eq!(parsed.emblem.abilities[0].kind, EmblemAbilityKind::Static);

        // Opponent draw-loss variant requires `$target.0`.
        let mut opp_draw = std_node.clone();
        opp_draw.insert("controller".into(), json!("$target.0"));
        opp_draw.insert("opponent_draw_loss_emblem_version".into(), json!(1));
        let parsed_opp =
            parse_create_compiled_emblem(6, &opp_draw).expect("valid opponent draw loss emblem");
        assert_eq!(
            parsed_opp.variant,
            CompiledEmblemVariant::OpponentDrawLoss { version: 1 }
        );

        // Mismatched controller + variant must fail closed.
        let mut bad = opp_draw;
        bad.insert("controller".into(), json!("$controller"));
        assert!(parse_create_compiled_emblem(6, &bad).is_err());
    }

    #[test]
    fn test_build_emblem_definition_all_three_outer_key_sets() {
        let sha = "0000000000000000000000000000000000000000000000000000000000000000";

        let standard = as_map(json!({
            "op": "create_compiled_emblem",
            "controller": "$controller",
            "emblem": {
                "schema_version": 1,
                "oracle_id": "oracle-elspeth",
                "abilities": [{
                    "capabilities": ["static_continuous"],
                    "event": "always",
                    "kind": "static",
                    "semantic_key": "creatures_buff",
                    "text": "Creatures you control get +2/+2."
                }]
            }
        }));
        let std_spec = parse_create_compiled_emblem(6, &standard).expect("standard emblem");
        let std_def = build_emblem_definition(
            &std_spec,
            "card:elspeth",
            "loyalty:minus_7",
            sha,
            "Elspeth Emblem",
        )
        .expect("build standard EmblemDefinition");
        assert!(std_def.static_only);
        assert_eq!(std_def.id, "emblem:oracle-elspeth:loyalty:minus_7");
        assert_eq!(
            std_def.ability_ids,
            vec!["card:elspeth:emblem:creatures_buff:0"]
        );

        let target_0 = as_map(json!({
            "op": "create_compiled_emblem",
            "controller": "$target.0",
            "opponent_draw_loss_emblem_version": 1,
            "emblem": {
                "schema_version": 1,
                "oracle_id": "oracle-draw-loss",
                "abilities": [{
                    "capabilities": ["triggered_draw"],
                    "event": "player_draw",
                    "kind": "triggered",
                    "semantic_key": "draw_loss",
                    "text": "Whenever you draw a card, you lose 2 life."
                }]
            }
        }));
        let tgt_spec = parse_create_compiled_emblem(6, &target_0).expect("target.0 emblem");
        let tgt_def = build_emblem_definition(
            &tgt_spec,
            "card:ob_nixilis",
            "loyalty:minus_8",
            sha,
            "Ob Nixilis Emblem",
        )
        .expect("build target.0 EmblemDefinition");
        assert!(!tgt_def.static_only);
        assert_eq!(tgt_def.id, "emblem:oracle-draw-loss:loyalty:minus_8");
        assert_eq!(
            tgt_def.ability_ids,
            vec!["card:ob_nixilis:emblem:draw_loss:0"]
        );

        let each_opp = as_map(json!({
            "op": "create_compiled_emblem",
            "controller": "$each_opponent",
            "each_opponent_upkeep_damage_emblem_version": 1,
            "emblem": {
                "schema_version": 1,
                "oracle_id": "oracle-upkeep-dmg",
                "abilities": [{
                    "capabilities": ["triggered_upkeep"],
                    "event": "upkeep",
                    "kind": "triggered",
                    "semantic_key": "upkeep_damage",
                    "text": "At the beginning of your upkeep, this emblem deals 5 damage to you."
                }]
            }
        }));
        let opp_spec = parse_create_compiled_emblem(6, &each_opp).expect("each_opponent emblem");
        let opp_def = build_emblem_definition(
            &opp_spec,
            "card:chandra",
            "loyalty:plus_2",
            sha,
            "Chandra Emblem",
        )
        .expect("build each_opponent EmblemDefinition");
        assert!(!opp_def.static_only);
        assert_eq!(opp_def.id, "emblem:oracle-upkeep-dmg:loyalty:plus_2");
        assert_eq!(
            opp_def.ability_ids,
            vec!["card:chandra:emblem:upkeep_damage:0"]
        );
    }

    #[test]
    fn test_lower_create_compiled_emblem_emits_operation_and_rejects() {
        use np_lowering_input::input::{AbilityIR, CardProgram, CardRecord};

        let record = CardRecord::default();
        let program = CardProgram::default();
        let ab = AbilityIR {
            ability_id: "loyalty:minus_7".into(),
            ..Default::default()
        };
        let mut ctx = LoweringContext::new(&record, &program, 6);
        ctx.current_ability = Some(&ab);
        let mut derivs = Vec::new();

        // Standard ($controller) -> RecipientRef::Controller.
        let std_node = as_map(json!({
            "op": "create_compiled_emblem",
            "controller": "$controller",
            "emblem": {
                "schema_version": 1,
                "oracle_id": "05e6b243-48a6-4a42-bc5f-413441de9c33",
                "abilities": [{
                    "capabilities": ["combat.block.flying", "object.emblem.compiled_abilities"],
                    "event": "characteristics.evaluate",
                    "kind": "static",
                    "semantic_key": "05e6b243:static:granted:1",
                    "text": "Creatures you control get +2/+2 and have flying."
                }]
            }
        }));
        let std_op = lower_create_compiled_emblem(&ctx, &std_node, &[], &mut derivs)
            .expect("standard emblem should lower");
        assert_eq!(
            std_op,
            Operation::CreateEmblem(CreateEmblemSpec {
                emblem_id: "emblem:05e6b243-48a6-4a42-bc5f-413441de9c33:loyalty:minus_7".into(),
                recipient: RecipientRef::Controller,
                count: 1,
            })
        );
        assert!(std_op.validate().is_ok());
        assert!(lower_create_compiled_emblem(&ctx, &std_node, &[TargetRequirement::Player], &mut derivs).is_err());

        // Without current_ability -> emblem:<oracle_id>.
        let ctx_no_ab = LoweringContext::new(&record, &program, 6);
        let no_ab_op = lower_create_compiled_emblem(&ctx_no_ab, &std_node, &[], &mut derivs)
            .expect("standard emblem without ability should lower");
        assert_eq!(
            no_ab_op,
            Operation::CreateEmblem(CreateEmblemSpec {
                emblem_id: "emblem:05e6b243-48a6-4a42-bc5f-413441de9c33".into(),
                recipient: RecipientRef::Controller,
                count: 1,
            })
        );

        // Opponent draw-loss ($target.0) -> RecipientRef::AnnouncedTarget { slot: 0 }.
        let mut opp_draw = std_node.clone();
        opp_draw.insert("controller".into(), json!("$target.0"));
        opp_draw.insert("opponent_draw_loss_emblem_version".into(), json!(1));
        assert!(lower_create_compiled_emblem(&ctx, &opp_draw, &[], &mut derivs).is_err());
        let opp_draw_op = lower_create_compiled_emblem(
            &ctx,
            &opp_draw,
            &[TargetRequirement::Player],
            &mut derivs,
        )
        .expect("target.0 emblem should lower");
        assert_eq!(
            opp_draw_op,
            Operation::CreateEmblem(CreateEmblemSpec {
                emblem_id: "emblem:05e6b243-48a6-4a42-bc5f-413441de9c33:loyalty:minus_7".into(),
                recipient: RecipientRef::AnnouncedTarget { slot: 0 },
                count: 1,
            })
        );

        // Each opponent upkeep damage ($each_opponent) -> RecipientRef::Opponents.
        let mut each_opp = std_node.clone();
        each_opp.insert("controller".into(), json!("$each_opponent"));
        each_opp.insert("each_opponent_upkeep_damage_emblem_version".into(), json!(1));
        let each_opp_op = lower_create_compiled_emblem(&ctx, &each_opp, &[], &mut derivs)
            .expect("each_opponent emblem should lower");
        assert_eq!(
            each_opp_op,
            Operation::CreateEmblem(CreateEmblemSpec {
                emblem_id: "emblem:05e6b243-48a6-4a42-bc5f-413441de9c33:loyalty:minus_7".into(),
                recipient: RecipientRef::Opponents,
                count: 1,
            })
        );
        assert!(
            lower_create_compiled_emblem(
                &ctx,
                &each_opp,
                &[TargetRequirement::Player],
                &mut derivs
            )
            .is_err()
        );

        // Pre-v6 fails closed.
        let mut ctx_v5 = LoweringContext::new(&record, &program, 5);
        ctx_v5.current_ability = Some(&ab);
        assert!(lower_create_compiled_emblem(&ctx_v5, &std_node, &[], &mut derivs).is_err());

        // Unsupported extra field fails closed.
        let mut bad_extra = std_node;
        bad_extra.insert("extra".into(), json!(true));
        assert!(lower_create_compiled_emblem(&ctx, &bad_extra, &[], &mut derivs).is_err());
    }
}
