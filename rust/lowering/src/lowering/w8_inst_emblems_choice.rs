//! W8_HOOKLIST:
//! // Wave 8G (`w8_inst_emblems_choice`) — additive zero-compile submodule for:
//! //   1. `create_compiled_emblem` (56 corpus nodes / 56 unique cards / 55 CL;
//! //      14 primary `card_issue` cards in `np_project_v6_wave7_final/results.jsonl`)
//! //   2. `choose_creature_type` (37 corpus nodes / 35 unique cards / 34 CL;
//! //      32 primary `card_issue` cards in `results.jsonl`)
//! //   3. `choose_option` `venture` (37 corpus nodes / 35 unique cards / 35 CL;
//! //      19 primary `card_issue` cards in `results.jsonl`)
//! //   4. `fixed_self_counter_keyword_action` `monstrosity` (29 corpus nodes /
//! //      29 unique cards / 29 CL; 24 primary `card_issue` cards in `results.jsonl`)
//! //
//! // Zero-compile additive standalone submodule: zero edits to existing files,
//! // zero `todo!`/`unimplemented!`, zero card-name dispatch, strict
//! // `#[serde(deny_unknown_fields)]` on every typed spec, exact-key validators,
//! // and explicit `schema_version >= 6` gating on every public entrypoint.
//! //
//! // 1. Module registration in `rust/rules-runtime/src/game/lowering/mod.rs`:
//! //      mod w8_inst_emblems_choice;
//! //
//! // 2. `create_compiled_emblem`:
//! //    - `lowering/instructions.rs:261`:
//! //        ("create_compiled_emblem", super::w8_inst_emblems_choice::lower_create_compiled_emblem),
//! //    - Supersedes `w7_inst_flow_special::lower_create_compiled_emblem` (line ~465).
//! //    - Required runtime variant: `Operation::CreateEmblem` + emblem catalog
//! //      admission (descriptor staged in `artifacts/emblem.rs`).
//! //
//! // 3. `choose_creature_type`:
//! //    - `lowering/instructions.rs:275`:
//! //        ("choose_creature_type", super::w8_inst_emblems_choice::lower_choose_creature_type),
//! //    - Supersedes `w7_inst_modal_choice::lower_unsupported_modal_choice_opcode` (line ~736).
//! //    - Required runtime variant: `Operation::ChooseCreatureType` (plus typed
//! //      chosen-type result / modifier / destruction / APNAP return payloads).
//! //
//! // 4. `choose_option` `venture`:
//! //    - `lowering/w7_inst_modal_choice.rs:337` (inside `lower_choose_option_w7`):
//! //        if map.contains_key("venture") {
//! //            return super::w8_inst_emblems_choice::lower_choose_option_venture(
//! //                ctx, map, targets, derivatives,
//! //            );
//! //        }
//! //    - Note: `lowering/choose_option.rs` (lines 480, 972) explicitly rejects
//! //      marker-subsystem key `"venture"`; keep it fail-closed until wired.
//! //    - Required runtime variant: `Operation::VentureIntoDungeon`.
//! //
//! // 5. `fixed_self_counter_keyword_action` `monstrosity`:
//! //    - `lowering/w9_counters_sets.rs:613` (inside `lower_adapt`):
//! //        "monstrosity" => {
//! //            return super::w8_inst_emblems_choice::lower_monstrosity(
//! //                ctx, map, targets, _derivatives,
//! //            );
//! //        }
//! //    - Required runtime variant: persistent `monstrous: bool` permanent
//! //      designation (CR 701.31a) + `Operation::Monstrosity { amount }`.

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

use _np_rules_native::game::artifacts::TokenDefinition;
use _np_rules_native::game::artifacts::action_targets::TargetRequirement;
use _np_rules_native::game::artifacts::emblem::{CreateEmblemSpec, EmblemDefinition};
use _np_rules_native::game::artifacts::instruction::{
    ChosenCreatureTypeResult, CreatureTypeAmount, CreatureTypeChoiceEffect,
    CreatureTypeTargetSet, Operation, RecipientRef,
};

use super::context::{
    LoweringContext, LoweringError, LoweringResult, exact_bool, exact_i32, exact_nonempty_str,
    exact_str, exact_str_list, exact_u16, exact_u32, require_version_one,
    exact_keys as has_exact_keys,
};

// ---------------------------------------------------------------------------
// Constants
// ---------------------------------------------------------------------------

pub const MIN_W8G_SCHEMA_VERSION: u16 = 6;

pub const OP_CREATE_COMPILED_EMBLEM: &str = "create_compiled_emblem";
pub const OP_CHOOSE_CREATURE_TYPE: &str = "choose_creature_type";
pub const OP_CHOOSE_OPTION: &str = "choose_option";
pub const OP_FIXED_SELF_COUNTER_KEYWORD_ACTION: &str = "fixed_self_counter_keyword_action";
pub const ACTION_MONSTROSITY: &str = "monstrosity";

pub const REF_CONTROLLER: &str = "$controller";
pub const REF_TARGET_0: &str = "$target.0";
pub const REF_EACH_OPPONENT: &str = "$each_opponent";
pub const REF_SOURCE: &str = "$source";
pub const REF_SOURCE_ZONE_OBJECT: &str = "$source.zone_object";

// Exact outer/inner key sets mined from `corpus_enriched_jsonl`.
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

const CCT_CARD_KEYS: &[&str] = &["card", "excluded", "op", "schema_version"];
const CCT_PREDICATE_KEYS: &[&str] = &["excluded", "op", "predicate", "schema_version"];
const CCT_RESULT_KEYS: &[&str] = &["chosen_creature_type_result", "op"];
const CCT_RESULT_WITH_TARGET_KEYS: &[&str] =
    &["chosen_creature_type_result", "op", "target_player"];
const CCT_RESULT_INNER_KEYS: &[&str] = &["result", "schema_version"];
const CCT_MODIFIER_KEYS: &[&str] = &["chosen_creature_type_modifier", "op"];
const CCT_MODIFIER_INNER_V1_KEYS: &[&str] = &["amount", "schema_version", "trample"];
const CCT_MODIFIER_INNER_V2_KEYS: &[&str] = &["amount", "schema_version", "toughness", "trample"];
const CCT_DESTRUCTION_KEYS: &[&str] = &["creature_type_destruction", "op"];
const CCT_DESTRUCTION_INNER_KEYS: &[&str] = &["schema_version", "scope"];
const CCT_APNAP_RETURN_KEYS: &[&str] = &["apnap_creature_type_return", "op"];
const CCT_SOURCE_ATTACHMENT_KEYS: &[&str] =
    &["kind", "relation", "required_card_type", "schema_version"];
const CCT_PREDICATE_OBJ_KEYS: &[&str] = &[
    "colors_all",
    "colors_any",
    "controller",
    "exclude_ref",
    "excluded_types",
    "include_phased_out",
    "keywords_all",
    "known_to_actor",
    "owner",
    "subtypes_all",
    "supertypes_all",
    "tapped",
    "token",
    "types_all",
    "types_any",
    "zones",
];
const CAST_X_EFFECT_AMOUNT_KEYS: &[&str] = &["coefficient", "kind", "schema_version"];

const VENTURE_OUTER_KEYS: &[&str] = &["op", "player", "venture"];
const VENTURE_INNER_KEYS: &[&str] = &["mode", "schema_version"];

const MONSTROSITY_OUTER_KEYS: &[&str] = &["action", "amount", "op", "source"];
const PUBLIC_QUERY_AMOUNT_KEYS: &[&str] = &[
    "binding_id",
    "coefficient",
    "kind",
    "quantity",
    "schema_version",
];

// ---------------------------------------------------------------------------
// Shared validation helpers
// ---------------------------------------------------------------------------

use super::context::require_v6_version as require_v6;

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
pub enum EmblemControllerRef {
    Controller,
    Target0,
    EachOpponent,
}

impl EmblemControllerRef {
    pub fn parse(raw: &str) -> LoweringResult<Self> {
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
pub enum EmblemAbilityKind {
    Static,
    Triggered,
    Activated,
}

impl EmblemAbilityKind {
    pub fn parse(raw: &str) -> LoweringResult<Self> {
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
pub enum CompiledEmblemVariant {
    Standard,
    OpponentDrawLoss { version: u16 },
    EachOpponentUpkeepDamage { version: u16 },
}

/// Single compiled ability descriptor inside an emblem payload.
#[derive(Clone, Debug, Eq, PartialEq, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct CompiledEmblemAbilitySpec {
    pub capabilities: Vec<String>,
    pub event: String,
    pub kind: EmblemAbilityKind,
    pub semantic_key: String,
    pub text: String,
}

/// Inner `emblem` object (exact keys: `abilities`, `oracle_id`, `schema_version`).
#[derive(Clone, Debug, Eq, PartialEq, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct CompiledEmblemPayloadSpec {
    pub abilities: Vec<CompiledEmblemAbilitySpec>,
    pub oracle_id: String,
    pub schema_version: u16,
}

/// Strict typed specification for `op: "create_compiled_emblem"`.
#[derive(Clone, Debug, Eq, PartialEq, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct CreateCompiledEmblemSpec {
    pub controller: EmblemControllerRef,
    pub variant: CompiledEmblemVariant,
    pub emblem: CompiledEmblemPayloadSpec,
}

impl CreateCompiledEmblemSpec {
    pub fn missing_variant_diagnostic(&self) -> &'static str {
        "unsupported effect instruction opcode `create_compiled_emblem`: Operation::CreateEmblem and emblem catalog admission are not yet wired"
    }
}

/// Parse and strictly validate a `create_compiled_emblem` instruction node.
pub fn parse_create_compiled_emblem(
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
/// Reuses `_np_rules_native::game::artifacts::emblem::EmblemDefinition` and
/// validates the resulting descriptor before returning.
pub fn build_emblem_definition(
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
    definition
        .validate()
        .map_err(|err| LoweringError::native(format!("invalid emblem definition: {err:?}")))?;
    Ok(definition)
}

/// Lower a validated `create_compiled_emblem` instruction into `Operation::CreateEmblem`.
pub fn lower_create_compiled_emblem(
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

// ---------------------------------------------------------------------------
// 2. `choose_creature_type`
// ---------------------------------------------------------------------------

/// `card` selector for `choose_creature_type` type-change instructions.
#[derive(Clone, Debug, Eq, PartialEq, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub enum ChooseCreatureTypeCardRef {
    SourceZoneObject,
    Target0,
    SourceAttachment {
        relation: String,
        required_card_type: String,
        schema_version: u16,
    },
}

/// Optional excluded creature subtype (corpus currently uses `null` or `"wall"`).
#[derive(Clone, Debug, Eq, PartialEq, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub enum ExcludedCreatureType {
    None,
    Subtype(String),
}

/// Closed set of all 10 observed `chosen_creature_type_result.result` kinds.
#[derive(Clone, Copy, Debug, Eq, PartialEq, Deserialize, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum ChosenCreatureTypeResultKind {
    ControlledCreaturePowerIndestructible,
    RevealUntilEntry,
    ControlledPermanentDraw,
    ControlledCountRevealEntry,
    OwnGraveyardCreatureReturn,
    ControlledCreatureTreasure,
    OtherControlledPermanentProtection,
    NonmatchingCreatureStats,
    TargetPlayerCreatureDrawAndLoss,
    NonmatchingCreatureReturn,
}

impl ChosenCreatureTypeResultKind {
    pub fn parse(raw: &str) -> LoweringResult<Self> {
        match raw {
            "controlled_creature_power_indestructible" => {
                Ok(Self::ControlledCreaturePowerIndestructible)
            }
            "reveal_until_entry" => Ok(Self::RevealUntilEntry),
            "controlled_permanent_draw" => Ok(Self::ControlledPermanentDraw),
            "controlled_count_reveal_entry" => Ok(Self::ControlledCountRevealEntry),
            "own_graveyard_creature_return" => Ok(Self::OwnGraveyardCreatureReturn),
            "controlled_creature_treasure" => Ok(Self::ControlledCreatureTreasure),
            "other_controlled_permanent_protection" => Ok(Self::OtherControlledPermanentProtection),
            "nonmatching_creature_stats" => Ok(Self::NonmatchingCreatureStats),
            "target_player_creature_draw_and_loss" => Ok(Self::TargetPlayerCreatureDrawAndLoss),
            "nonmatching_creature_return" => Ok(Self::NonmatchingCreatureReturn),
            other => Err(LoweringError::native(format!(
                "choose_creature_type: unsupported chosen_creature_type_result `{other}`"
            ))),
        }
    }

    pub const fn expected_schema_version(self) -> u16 {
        match self {
            Self::ControlledPermanentDraw
            | Self::RevealUntilEntry
            | Self::OwnGraveyardCreatureReturn
            | Self::NonmatchingCreatureStats
            | Self::NonmatchingCreatureReturn => 1,
            Self::OtherControlledPermanentProtection => 2,
            Self::TargetPlayerCreatureDrawAndLoss => 3,
            Self::ControlledCreatureTreasure => 4,
            Self::ControlledCreaturePowerIndestructible => 5,
            Self::ControlledCountRevealEntry => 6,
        }
    }

    pub const fn requires_target_player(self) -> bool {
        matches!(self, Self::TargetPlayerCreatureDrawAndLoss)
    }
}

/// Amount expression inside `chosen_creature_type_modifier`.
#[derive(Clone, Copy, Debug, Eq, PartialEq, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub enum CreatureTypeModifierAmount {
    Fixed(i32),
    CastX {
        coefficient: i32,
        schema_version: u16,
    },
}

/// Scope for `creature_type_destruction`.
#[derive(Clone, Copy, Debug, Eq, PartialEq, Deserialize, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum CreatureTypeDestructionScope {
    Matching,
    Nonmatching,
}

/// Strict typed specification for all 7 `choose_creature_type` corpus forms.
#[derive(Clone, Debug, Eq, PartialEq, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub enum ChooseCreatureTypeSpec {
    CardChange {
        card: ChooseCreatureTypeCardRef,
        excluded: ExcludedCreatureType,
        schema_version: u16,
    },
    PredicateChange {
        excluded: ExcludedCreatureType,
        predicate_json: Value,
        schema_version: u16,
    },
    ResultEffect {
        result: ChosenCreatureTypeResultKind,
        schema_version: u16,
        target_player_target0: bool,
    },
    ModifierEffect {
        amount: CreatureTypeModifierAmount,
        toughness: Option<i32>,
        trample: bool,
        schema_version: u16,
    },
    DestructionEffect {
        scope: CreatureTypeDestructionScope,
        schema_version: u16,
    },
    ApnapReturn {
        version: u16,
    },
}

impl ChooseCreatureTypeSpec {
    pub fn missing_variant_diagnostic(&self) -> &'static str {
        "choose_creature_type requires unimplemented runtime variant Operation::ChooseCreatureType"
    }
}

fn parse_excluded_creature_type(value: &Value) -> LoweringResult<ExcludedCreatureType> {
    if value.is_null() {
        return Ok(ExcludedCreatureType::None);
    }
    let s = exact_nonempty_str(value, "choose_creature_type.excluded")?;
    if s.trim().is_empty() {
        return Err(LoweringError::native(
            "choose_creature_type.excluded must not be whitespace-only",
        ));
    }
    Ok(ExcludedCreatureType::Subtype(s.to_owned()))
}

/// Parse and strictly validate any corpus `choose_creature_type` instruction node.
pub fn parse_choose_creature_type(
    schema_version: u16,
    map: &Map<String, Value>,
) -> LoweringResult<ChooseCreatureTypeSpec> {
    require_v6(schema_version, OP_CHOOSE_CREATURE_TYPE)?;
    if exact_str(
        require_field(map, "op", OP_CHOOSE_CREATURE_TYPE)?,
        "choose_creature_type.op",
    )? != OP_CHOOSE_CREATURE_TYPE
    {
        return Err(LoweringError::native("expected op `choose_creature_type`"));
    }

    if map.contains_key("card") {
        require_exact_keys(map, CCT_CARD_KEYS, OP_CHOOSE_CREATURE_TYPE)?;
        let node_sv = exact_u16(
            require_field(map, "schema_version", OP_CHOOSE_CREATURE_TYPE)?,
            "choose_creature_type.schema_version",
        )?;
        if node_sv != 2 {
            return Err(LoweringError::native(format!(
                "choose_creature_type (card): expected schema_version 2, got {node_sv}"
            )));
        }
        let card_val = require_field(map, "card", OP_CHOOSE_CREATURE_TYPE)?;
        let card = if let Some(s) = card_val.as_str() {
            match s {
                REF_SOURCE_ZONE_OBJECT => ChooseCreatureTypeCardRef::SourceZoneObject,
                REF_TARGET_0 => ChooseCreatureTypeCardRef::Target0,
                other => {
                    return Err(LoweringError::native(format!(
                        "choose_creature_type.card: unsupported ref `{other}`"
                    )));
                }
            }
        } else if let Some(card_obj) = card_val.as_object() {
            require_exact_keys(
                card_obj,
                CCT_SOURCE_ATTACHMENT_KEYS,
                "choose_creature_type.card",
            )?;
            if exact_str(
                require_field(card_obj, "kind", "choose_creature_type.card")?,
                "choose_creature_type.card.kind",
            )? != "source_attachment"
            {
                return Err(LoweringError::native(
                    "choose_creature_type.card.kind must be `source_attachment`",
                ));
            }
            let att_sv = exact_u16(
                require_field(card_obj, "schema_version", "choose_creature_type.card")?,
                "choose_creature_type.card.schema_version",
            )?;
            if att_sv != 2 {
                return Err(LoweringError::native(format!(
                    "choose_creature_type.card: expected schema_version 2, got {att_sv}"
                )));
            }
            let relation = exact_nonempty_str(
                require_field(card_obj, "relation", "choose_creature_type.card")?,
                "choose_creature_type.card.relation",
            )?;
            if relation != "enchanted_object" {
                return Err(LoweringError::native(format!(
                    "choose_creature_type.card.relation: expected `enchanted_object`, got `{relation}`"
                )));
            }
            let required_card_type = exact_nonempty_str(
                require_field(card_obj, "required_card_type", "choose_creature_type.card")?,
                "choose_creature_type.card.required_card_type",
            )?;
            if required_card_type != "permanent" {
                return Err(LoweringError::native(format!(
                    "choose_creature_type.card.required_card_type: expected `permanent`, got `{required_card_type}`"
                )));
            }
            ChooseCreatureTypeCardRef::SourceAttachment {
                relation: relation.to_owned(),
                required_card_type: required_card_type.to_owned(),
                schema_version: att_sv,
            }
        } else {
            return Err(LoweringError::native(
                "choose_creature_type.card must be a string ref or source_attachment object",
            ));
        };
        let excluded =
            parse_excluded_creature_type(require_field(map, "excluded", OP_CHOOSE_CREATURE_TYPE)?)?;
        return Ok(ChooseCreatureTypeSpec::CardChange {
            card,
            excluded,
            schema_version: node_sv,
        });
    }

    if map.contains_key("predicate") {
        require_exact_keys(map, CCT_PREDICATE_KEYS, OP_CHOOSE_CREATURE_TYPE)?;
        let node_sv = exact_u16(
            require_field(map, "schema_version", OP_CHOOSE_CREATURE_TYPE)?,
            "choose_creature_type.schema_version",
        )?;
        if node_sv != 2 {
            return Err(LoweringError::native(format!(
                "choose_creature_type (predicate): expected schema_version 2, got {node_sv}"
            )));
        }
        let excluded =
            parse_excluded_creature_type(require_field(map, "excluded", OP_CHOOSE_CREATURE_TYPE)?)?;
        let predicate_val = require_field(map, "predicate", OP_CHOOSE_CREATURE_TYPE)?;
        let predicate_obj = predicate_val.as_object().ok_or_else(|| {
            LoweringError::native("choose_creature_type.predicate must be a JSON object")
        })?;
        require_exact_keys(
            predicate_obj,
            CCT_PREDICATE_OBJ_KEYS,
            "choose_creature_type.predicate",
        )?;
        let controller_val = require_field(predicate_obj, "controller", "choose_creature_type.predicate")?;
        if !controller_val.is_null() {
            let c = exact_str(controller_val, "choose_creature_type.predicate.controller")?;
            if c != REF_CONTROLLER {
                return Err(LoweringError::native(format!(
                    "choose_creature_type.predicate.controller: expected null or `$controller`, got `{c}`"
                )));
            }
        }
        let types_all = exact_str_list(
            require_field(predicate_obj, "types_all", "choose_creature_type.predicate")?,
            "choose_creature_type.predicate.types_all",
        )?;
        if types_all != ["creature"] {
            return Err(LoweringError::native(format!(
                "choose_creature_type.predicate.types_all: expected [\"creature\"], got {types_all:?}"
            )));
        }
        let zones = exact_str_list(
            require_field(predicate_obj, "zones", "choose_creature_type.predicate")?,
            "choose_creature_type.predicate.zones",
        )?;
        if zones != ["battlefield"] {
            return Err(LoweringError::native(format!(
                "choose_creature_type.predicate.zones: expected [\"battlefield\"], got {zones:?}"
            )));
        }
        let _ = exact_bool(
            require_field(
                predicate_obj,
                "include_phased_out",
                "choose_creature_type.predicate",
            )?,
            "choose_creature_type.predicate.include_phased_out",
        )?;
        return Ok(ChooseCreatureTypeSpec::PredicateChange {
            excluded,
            predicate_json: predicate_val.clone(),
            schema_version: node_sv,
        });
    }

    if map.contains_key("chosen_creature_type_result") {
        let target_player_target0 = if map.contains_key("target_player") {
            require_exact_keys(map, CCT_RESULT_WITH_TARGET_KEYS, OP_CHOOSE_CREATURE_TYPE)?;
            let tp = exact_str(
                require_field(map, "target_player", OP_CHOOSE_CREATURE_TYPE)?,
                "choose_creature_type.target_player",
            )?;
            if tp != REF_TARGET_0 {
                return Err(LoweringError::native(format!(
                    "choose_creature_type.target_player: expected `$target.0`, got `{tp}`"
                )));
            }
            true
        } else {
            require_exact_keys(map, CCT_RESULT_KEYS, OP_CHOOSE_CREATURE_TYPE)?;
            false
        };
        let inner = require_field(map, "chosen_creature_type_result", OP_CHOOSE_CREATURE_TYPE)?
            .as_object()
            .ok_or_else(|| {
                LoweringError::native(
                    "choose_creature_type.chosen_creature_type_result must be an object",
                )
            })?;
        require_exact_keys(
            inner,
            CCT_RESULT_INNER_KEYS,
            "choose_creature_type.chosen_creature_type_result",
        )?;
        let result = ChosenCreatureTypeResultKind::parse(exact_str(
            require_field(inner, "result", "chosen_creature_type_result")?,
            "chosen_creature_type_result.result",
        )?)?;
        let inner_sv = exact_u16(
            require_field(inner, "schema_version", "chosen_creature_type_result")?,
            "chosen_creature_type_result.schema_version",
        )?;
        let expected_sv = result.expected_schema_version();
        if inner_sv != expected_sv {
            return Err(LoweringError::native(format!(
                "chosen_creature_type_result `{result:?}`: expected schema_version {expected_sv}, got {inner_sv}"
            )));
        }
        if target_player_target0 != result.requires_target_player() {
            return Err(LoweringError::native(format!(
                "chosen_creature_type_result `{result:?}`: target_player presence {target_player_target0} does not match required {}",
                result.requires_target_player()
            )));
        }
        return Ok(ChooseCreatureTypeSpec::ResultEffect {
            result,
            schema_version: inner_sv,
            target_player_target0,
        });
    }

    if map.contains_key("chosen_creature_type_modifier") {
        require_exact_keys(map, CCT_MODIFIER_KEYS, OP_CHOOSE_CREATURE_TYPE)?;
        let inner = require_field(
            map,
            "chosen_creature_type_modifier",
            OP_CHOOSE_CREATURE_TYPE,
        )?
        .as_object()
        .ok_or_else(|| {
            LoweringError::native(
                "choose_creature_type.chosen_creature_type_modifier must be an object",
            )
        })?;
        let inner_sv = exact_u16(
            require_field(inner, "schema_version", "chosen_creature_type_modifier")?,
            "chosen_creature_type_modifier.schema_version",
        )?;
        let toughness = match inner_sv {
            1 => {
                require_exact_keys(
                    inner,
                    CCT_MODIFIER_INNER_V1_KEYS,
                    "chosen_creature_type_modifier",
                )?;
                None
            }
            2 => {
                require_exact_keys(
                    inner,
                    CCT_MODIFIER_INNER_V2_KEYS,
                    "chosen_creature_type_modifier",
                )?;
                Some(exact_i32(
                    require_field(inner, "toughness", "chosen_creature_type_modifier")?,
                    "chosen_creature_type_modifier.toughness",
                )?)
            }
            other => {
                return Err(LoweringError::native(format!(
                    "chosen_creature_type_modifier: unsupported schema_version {other}"
                )));
            }
        };
        let trample = exact_bool(
            require_field(inner, "trample", "chosen_creature_type_modifier")?,
            "chosen_creature_type_modifier.trample",
        )?;
        let amount_val = require_field(inner, "amount", "chosen_creature_type_modifier")?;
        let amount = if let Some(obj) = amount_val.as_object() {
            require_exact_keys(
                obj,
                CAST_X_EFFECT_AMOUNT_KEYS,
                "chosen_creature_type_modifier.amount",
            )?;
            if exact_str(
                require_field(obj, "kind", "chosen_creature_type_modifier.amount")?,
                "chosen_creature_type_modifier.amount.kind",
            )? != "cast_x_effect_amount"
            {
                return Err(LoweringError::native(
                    "chosen_creature_type_modifier.amount.kind must be `cast_x_effect_amount`",
                ));
            }
            let x_sv = exact_u16(
                require_field(
                    obj,
                    "schema_version",
                    "chosen_creature_type_modifier.amount",
                )?,
                "chosen_creature_type_modifier.amount.schema_version",
            )?;
            if x_sv != 1 {
                return Err(LoweringError::native(format!(
                    "cast_x_effect_amount: expected schema_version 1, got {x_sv}"
                )));
            }
            CreatureTypeModifierAmount::CastX {
                coefficient: exact_i32(
                    require_field(obj, "coefficient", "chosen_creature_type_modifier.amount")?,
                    "chosen_creature_type_modifier.amount.coefficient",
                )?,
                schema_version: x_sv,
            }
        } else {
            CreatureTypeModifierAmount::Fixed(exact_i32(
                amount_val,
                "chosen_creature_type_modifier.amount",
            )?)
        };
        return Ok(ChooseCreatureTypeSpec::ModifierEffect {
            amount,
            toughness,
            trample,
            schema_version: inner_sv,
        });
    }

    if map.contains_key("creature_type_destruction") {
        require_exact_keys(map, CCT_DESTRUCTION_KEYS, OP_CHOOSE_CREATURE_TYPE)?;
        let inner = require_field(map, "creature_type_destruction", OP_CHOOSE_CREATURE_TYPE)?
            .as_object()
            .ok_or_else(|| {
                LoweringError::native(
                    "choose_creature_type.creature_type_destruction must be an object",
                )
            })?;
        require_exact_keys(
            inner,
            CCT_DESTRUCTION_INNER_KEYS,
            "creature_type_destruction",
        )?;
        require_version_one(
            require_field(inner, "schema_version", "creature_type_destruction")?,
            "creature_type_destruction.schema_version",
        )?;
        let scope = match exact_str(
            require_field(inner, "scope", "creature_type_destruction")?,
            "creature_type_destruction.scope",
        )? {
            "matching" => CreatureTypeDestructionScope::Matching,
            "nonmatching" => CreatureTypeDestructionScope::Nonmatching,
            other => {
                return Err(LoweringError::native(format!(
                    "creature_type_destruction.scope: unsupported `{other}`"
                )));
            }
        };
        return Ok(ChooseCreatureTypeSpec::DestructionEffect {
            scope,
            schema_version: 1,
        });
    }

    if map.contains_key("apnap_creature_type_return") {
        require_exact_keys(map, CCT_APNAP_RETURN_KEYS, OP_CHOOSE_CREATURE_TYPE)?;
        require_version_one(
            require_field(map, "apnap_creature_type_return", OP_CHOOSE_CREATURE_TYPE)?,
            "choose_creature_type.apnap_creature_type_return",
        )?;
        return Ok(ChooseCreatureTypeSpec::ApnapReturn { version: 1 });
    }

    Err(LoweringError::native(
        "choose_creature_type: unrecognized instruction envelope",
    ))
}

/// Lower any validated corpus `choose_creature_type` instruction into `Operation::ChooseCreatureType`.
pub fn lower_choose_creature_type(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    let spec = parse_choose_creature_type(ctx.schema_version, map)?;
    let requires_target_0 = matches!(
        spec,
        ChooseCreatureTypeSpec::CardChange {
            card: ChooseCreatureTypeCardRef::Target0,
            ..
        } | ChooseCreatureTypeSpec::ResultEffect {
            target_player_target0: true,
            ..
        }
    );
    if requires_target_0 {
        if targets.len() != 1 {
            return Err(LoweringError::native(format!(
                "choose_creature_type (`$target.0`) requires exactly 1 target requirement, got {}",
                targets.len()
            )));
        }
    } else if !targets.is_empty() {
        return Err(LoweringError::native(format!(
            "choose_creature_type does not accept targets, got {}",
            targets.len()
        )));
    }
    let (excluded, effect) = match spec {
        ChooseCreatureTypeSpec::CardChange {
            card,
            excluded,
            schema_version: _,
        } => {
            let targets = match card {
                ChooseCreatureTypeCardRef::SourceZoneObject => {
                    CreatureTypeTargetSet::SourceZoneObject
                }
                ChooseCreatureTypeCardRef::Target0 => CreatureTypeTargetSet::Target0,
                ChooseCreatureTypeCardRef::SourceAttachment { .. } => {
                    CreatureTypeTargetSet::SourceEnchantedPermanent
                }
            };
            let excluded = match excluded {
                ExcludedCreatureType::None => None,
                ExcludedCreatureType::Subtype(s) => Some(s),
            };
            (excluded, CreatureTypeChoiceEffect::SetSubtypes { targets })
        }
        ChooseCreatureTypeSpec::PredicateChange {
            excluded,
            predicate_json,
            schema_version: _,
        } => {
            let controller_only = match predicate_json.get("controller") {
                Some(Value::Null) => false,
                Some(Value::String(s)) if s == REF_CONTROLLER => true,
                other => {
                    return Err(LoweringError::native(format!(
                        "choose_creature_type.predicate.controller: expected null or `$controller`, got `{other:?}`"
                    )));
                }
            };
            let excluded = match excluded {
                ExcludedCreatureType::None => None,
                ExcludedCreatureType::Subtype(s) => Some(s),
            };
            (
                excluded,
                CreatureTypeChoiceEffect::SetSubtypes {
                    targets: CreatureTypeTargetSet::BattlefieldCreatures { controller_only },
                },
            )
        }
        ChooseCreatureTypeSpec::ModifierEffect {
            amount,
            toughness,
            trample,
            schema_version: _,
        } => {
            let power = match amount {
                CreatureTypeModifierAmount::Fixed(n) => CreatureTypeAmount::Fixed(n),
                CreatureTypeModifierAmount::CastX {
                    coefficient,
                    schema_version: _,
                } => CreatureTypeAmount::CastX { coefficient },
            };
            let toughness = match toughness {
                Some(t) => CreatureTypeAmount::Fixed(t),
                None => power,
            };
            (
                None,
                CreatureTypeChoiceEffect::ModifyMatching {
                    power,
                    toughness,
                    trample,
                },
            )
        }
        ChooseCreatureTypeSpec::DestructionEffect {
            scope,
            schema_version: _,
        } => {
            let matching = match scope {
                CreatureTypeDestructionScope::Matching => true,
                CreatureTypeDestructionScope::Nonmatching => false,
            };
            (None, CreatureTypeChoiceEffect::Destroy { matching })
        }
        ChooseCreatureTypeSpec::ResultEffect {
            result,
            schema_version: _,
            target_player_target0,
        } => {
            let kind = match result {
                ChosenCreatureTypeResultKind::ControlledCreaturePowerIndestructible => {
                    ChosenCreatureTypeResult::ControlledCreaturePowerIndestructible
                }
                ChosenCreatureTypeResultKind::RevealUntilEntry => {
                    ChosenCreatureTypeResult::RevealUntilEntry
                }
                ChosenCreatureTypeResultKind::ControlledPermanentDraw => {
                    ChosenCreatureTypeResult::ControlledPermanentDraw
                }
                ChosenCreatureTypeResultKind::ControlledCountRevealEntry => {
                    ChosenCreatureTypeResult::ControlledCountRevealEntry
                }
                ChosenCreatureTypeResultKind::OwnGraveyardCreatureReturn => {
                    ChosenCreatureTypeResult::OwnGraveyardCreatureReturn
                }
                ChosenCreatureTypeResultKind::ControlledCreatureTreasure => {
                    ChosenCreatureTypeResult::ControlledCreatureTreasure
                }
                ChosenCreatureTypeResultKind::OtherControlledPermanentProtection => {
                    ChosenCreatureTypeResult::OtherControlledPermanentProtection
                }
                ChosenCreatureTypeResultKind::NonmatchingCreatureStats => {
                    ChosenCreatureTypeResult::NonmatchingCreatureStats
                }
                ChosenCreatureTypeResultKind::TargetPlayerCreatureDrawAndLoss => {
                    ChosenCreatureTypeResult::TargetPlayerCreatureDrawAndLoss
                }
                ChosenCreatureTypeResultKind::NonmatchingCreatureReturn => {
                    ChosenCreatureTypeResult::NonmatchingCreatureReturn
                }
            };
            let target_player = if target_player_target0 {
                Some(RecipientRef::AnnouncedTarget { slot: 0 })
            } else {
                None
            };
            (
                None,
                CreatureTypeChoiceEffect::Result {
                    kind,
                    target_player,
                },
            )
        }
        ChooseCreatureTypeSpec::ApnapReturn { version: _ } => {
            (None, CreatureTypeChoiceEffect::ApnapGraveyardReturn)
        }
    };
    let op = Operation::ChooseCreatureType { excluded, effect };
    op.validate()
        .map_err(|e| LoweringError::native(e.detail))?;
    Ok(op)
}

// ---------------------------------------------------------------------------
// 3. `choose_option` `venture`
// ---------------------------------------------------------------------------

/// Inner `venture` payload (exact keys: `mode`, `schema_version`).
#[derive(Clone, Debug, Eq, PartialEq, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct VenturePayloadSpec {
    pub mode: String,
    pub schema_version: u16,
}

/// Strict typed specification for `{"op": "choose_option", "player": "$controller", "venture": ...}`.
#[derive(Clone, Debug, Eq, PartialEq, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseOptionVentureSpec {
    pub player: String,
    pub venture: VenturePayloadSpec,
}

impl ChooseOptionVentureSpec {
    pub fn missing_variant_diagnostic(&self) -> &'static str {
        "`choose_option` has unsupported field or marker subsystem `venture` (requires Operation::VentureIntoDungeon)"
    }
}

/// Parse and strictly validate a `choose_option` `venture` instruction node.
pub fn parse_choose_option_venture(
    schema_version: u16,
    map: &Map<String, Value>,
) -> LoweringResult<ChooseOptionVentureSpec> {
    require_v6(schema_version, "choose_option `venture`")?;
    require_exact_keys(map, VENTURE_OUTER_KEYS, "choose_option `venture`")?;
    if exact_str(
        require_field(map, "op", "choose_option `venture`")?,
        "choose_option.op",
    )? != OP_CHOOSE_OPTION
    {
        return Err(LoweringError::native("expected op `choose_option`"));
    }
    let player = exact_str(
        require_field(map, "player", "choose_option `venture`")?,
        "choose_option.player",
    )?;
    if player != REF_CONTROLLER {
        return Err(LoweringError::native(format!(
            "choose_option `venture`: expected player `$controller`, got `{player}`"
        )));
    }
    let venture_map = require_field(map, "venture", "choose_option `venture`")?
        .as_object()
        .ok_or_else(|| LoweringError::native("choose_option.venture must be a JSON object"))?;
    require_exact_keys(venture_map, VENTURE_INNER_KEYS, "choose_option.venture")?;
    let mode = exact_str(
        require_field(venture_map, "mode", "choose_option.venture")?,
        "choose_option.venture.mode",
    )?;
    if mode != "ordinary" {
        return Err(LoweringError::native(format!(
            "choose_option.venture.mode: expected `ordinary`, got `{mode}`"
        )));
    }
    require_version_one(
        require_field(venture_map, "schema_version", "choose_option.venture")?,
        "choose_option.venture.schema_version",
    )?;
    Ok(ChooseOptionVentureSpec {
        player: player.to_owned(),
        venture: VenturePayloadSpec {
            mode: mode.to_owned(),
            schema_version: 1,
        },
    })
}

/// Fail-closed lowering entrypoint ready to hook into `w7_inst_modal_choice::lower_choose_option_w7`.
pub fn lower_choose_option_venture(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    _targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    let spec = parse_choose_option_venture(ctx.schema_version, map)?;
    Err(LoweringError::native(spec.missing_variant_diagnostic()))
}

// ---------------------------------------------------------------------------
// 4. `fixed_self_counter_keyword_action` `monstrosity`
// ---------------------------------------------------------------------------

/// `amount` field for `monstrosity` (28 fixed `u32` + 1 dynamic `public_query_effect_amount`).
#[derive(Clone, Debug, Eq, PartialEq, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub enum MonstrosityAmountSpec {
    Fixed(u32),
    PublicQueryEffectAmount {
        binding_id: String,
        coefficient: i32,
        quantity_json: Value,
        schema_version: u16,
    },
}

/// Strict typed specification for `fixed_self_counter_keyword_action` `monstrosity`.
#[derive(Clone, Debug, Eq, PartialEq, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct MonstrositySpec {
    pub source: String,
    pub amount: MonstrosityAmountSpec,
}

impl MonstrositySpec {
    pub fn missing_variant_diagnostic(&self) -> &'static str {
        "fixed_self_counter_keyword_action `monstrosity` is unrepresented; requires monstrous permanent designation + `Operation::Monstrosity { amount }`"
    }
}

/// Parse and strictly validate a `fixed_self_counter_keyword_action` `monstrosity` node.
pub fn parse_monstrosity(
    schema_version: u16,
    map: &Map<String, Value>,
) -> LoweringResult<MonstrositySpec> {
    require_v6(schema_version, "monstrosity")?;
    require_exact_keys(map, MONSTROSITY_OUTER_KEYS, "monstrosity")?;
    if exact_str(require_field(map, "op", "monstrosity")?, "monstrosity.op")?
        != OP_FIXED_SELF_COUNTER_KEYWORD_ACTION
    {
        return Err(LoweringError::native(
            "expected op `fixed_self_counter_keyword_action`",
        ));
    }
    if exact_str(
        require_field(map, "action", "monstrosity")?,
        "monstrosity.action",
    )? != ACTION_MONSTROSITY
    {
        return Err(LoweringError::native("expected action `monstrosity`"));
    }
    let source = exact_str(
        require_field(map, "source", "monstrosity")?,
        "monstrosity.source",
    )?;
    if source != REF_SOURCE {
        return Err(LoweringError::native(format!(
            "monstrosity.source: expected `$source`, got `{source}`"
        )));
    }
    let amount_val = require_field(map, "amount", "monstrosity")?;
    let amount = if let Some(obj) = amount_val.as_object() {
        require_exact_keys(obj, PUBLIC_QUERY_AMOUNT_KEYS, "monstrosity.amount")?;
        if exact_str(
            require_field(obj, "kind", "monstrosity.amount")?,
            "monstrosity.amount.kind",
        )? != "public_query_effect_amount"
        {
            return Err(LoweringError::native(
                "monstrosity.amount.kind must be `public_query_effect_amount`",
            ));
        }
        let amt_sv = exact_u16(
            require_field(obj, "schema_version", "monstrosity.amount")?,
            "monstrosity.amount.schema_version",
        )?;
        if amt_sv != 2 {
            return Err(LoweringError::native(format!(
                "monstrosity.amount: expected schema_version 2, got {amt_sv}"
            )));
        }
        let quantity = require_field(obj, "quantity", "monstrosity.amount")?;
        if !quantity.is_object() {
            return Err(LoweringError::native(
                "monstrosity.amount.quantity must be a JSON object",
            ));
        }
        MonstrosityAmountSpec::PublicQueryEffectAmount {
            binding_id: exact_nonempty_str(
                require_field(obj, "binding_id", "monstrosity.amount")?,
                "monstrosity.amount.binding_id",
            )?
            .to_owned(),
            coefficient: exact_i32(
                require_field(obj, "coefficient", "monstrosity.amount")?,
                "monstrosity.amount.coefficient",
            )?,
            quantity_json: quantity.clone(),
            schema_version: amt_sv,
        }
    } else {
        let n = exact_u32(amount_val, "monstrosity.amount")?;
        if n == 0 {
            return Err(LoweringError::native(
                "monstrosity.amount must be a positive integer",
            ));
        }
        MonstrosityAmountSpec::Fixed(n)
    };

    Ok(MonstrositySpec {
        source: source.to_owned(),
        amount,
    })
}

/// Fail-closed lowering entrypoint ready to hook into `w9_counters_sets::lower_adapt`.
pub fn lower_monstrosity(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    _targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    let spec = parse_monstrosity(ctx.schema_version, map)?;
    Err(LoweringError::native(spec.missing_variant_diagnostic()))
}

// ---------------------------------------------------------------------------
// Focused unit tests (5 tests)
// ---------------------------------------------------------------------------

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
    fn test_choose_creature_type_all_variants_and_rejects() {
        let card = as_map(json!({
            "op": "choose_creature_type",
            "card": "$target.0",
            "excluded": "wall",
            "schema_version": 2
        }));
        assert!(matches!(
            parse_choose_creature_type(6, &card).unwrap(),
            ChooseCreatureTypeSpec::CardChange {
                card: ChooseCreatureTypeCardRef::Target0,
                excluded: ExcludedCreatureType::Subtype(_),
                schema_version: 2,
            }
        ));

        let result_with_tp = as_map(json!({
            "op": "choose_creature_type",
            "target_player": "$target.0",
            "chosen_creature_type_result": {
                "result": "target_player_creature_draw_and_loss",
                "schema_version": 3
            }
        }));
        assert!(matches!(
            parse_choose_creature_type(6, &result_with_tp).unwrap(),
            ChooseCreatureTypeSpec::ResultEffect {
                result: ChosenCreatureTypeResultKind::TargetPlayerCreatureDrawAndLoss,
                schema_version: 3,
                target_player_target0: true,
            }
        ));

        let modifier_x = as_map(json!({
            "op": "choose_creature_type",
            "chosen_creature_type_modifier": {
                "amount": {"coefficient": 1, "kind": "cast_x_effect_amount", "schema_version": 1},
                "schema_version": 1,
                "trample": false
            }
        }));
        assert!(matches!(
            parse_choose_creature_type(6, &modifier_x).unwrap(),
            ChooseCreatureTypeSpec::ModifierEffect {
                amount: CreatureTypeModifierAmount::CastX {
                    coefficient: 1,
                    schema_version: 1
                },
                toughness: None,
                trample: false,
                schema_version: 1,
            }
        ));

        let destruction = as_map(json!({
            "op": "choose_creature_type",
            "creature_type_destruction": {"schema_version": 1, "scope": "nonmatching"}
        }));
        assert!(matches!(
            parse_choose_creature_type(6, &destruction).unwrap(),
            ChooseCreatureTypeSpec::DestructionEffect {
                scope: CreatureTypeDestructionScope::Nonmatching,
                schema_version: 1,
            }
        ));

        let apnap = as_map(json!({
            "op": "choose_creature_type",
            "apnap_creature_type_return": 1
        }));
        assert_eq!(
            parse_choose_creature_type(6, &apnap).unwrap(),
            ChooseCreatureTypeSpec::ApnapReturn { version: 1 }
        );

        let bad_result = as_map(json!({
            "op": "choose_creature_type",
            "chosen_creature_type_result": {"result": "unknown_kind", "schema_version": 1}
        }));
        assert!(parse_choose_creature_type(6, &bad_result).is_err());

        // Exact (result, schema_version, target_player) matrix for all 10 corpus kinds.
        let result_matrix = [
            ("controlled_permanent_draw", 1, false),
            ("reveal_until_entry", 1, false),
            ("own_graveyard_creature_return", 1, false),
            ("nonmatching_creature_stats", 1, false),
            ("nonmatching_creature_return", 1, false),
            ("other_controlled_permanent_protection", 2, false),
            ("target_player_creature_draw_and_loss", 3, true),
            ("controlled_creature_treasure", 4, false),
            ("controlled_creature_power_indestructible", 5, false),
            ("controlled_count_reveal_entry", 6, false),
        ];
        for (kind, sv, needs_tp) in result_matrix {
            let mut node = json!({
                "op": "choose_creature_type",
                "chosen_creature_type_result": {"result": kind, "schema_version": sv}
            });
            if needs_tp {
                node.as_object_mut()
                    .unwrap()
                    .insert("target_player".into(), json!("$target.0"));
            }
            assert!(
                parse_choose_creature_type(6, &as_map(node)).is_ok(),
                "expected valid result `{kind}` v{sv}"
            );

            // Wrong schema_version must fail closed.
            let mut wrong_sv = json!({
                "op": "choose_creature_type",
                "chosen_creature_type_result": {"result": kind, "schema_version": sv + 1}
            });
            if needs_tp {
                wrong_sv
                    .as_object_mut()
                    .unwrap()
                    .insert("target_player".into(), json!("$target.0"));
            }
            assert!(parse_choose_creature_type(6, &as_map(wrong_sv)).is_err());
        }

        // Missing target_player on target_player_creature_draw_and_loss must fail closed.
        let missing_tp = as_map(json!({
            "op": "choose_creature_type",
            "chosen_creature_type_result": {
                "result": "target_player_creature_draw_and_loss",
                "schema_version": 3
            }
        }));
        assert!(parse_choose_creature_type(6, &missing_tp).is_err());

        // Unexpected target_player on Distant Melody result must fail closed.
        let extra_tp = as_map(json!({
            "op": "choose_creature_type",
            "target_player": "$target.0",
            "chosen_creature_type_result": {
                "result": "controlled_permanent_draw",
                "schema_version": 1
            }
        }));
        assert!(parse_choose_creature_type(6, &extra_tp).is_err());

        // SourceAttachment exact contract (Mistform Mask).
        let att_ok = as_map(json!({
            "op": "choose_creature_type",
            "card": {
                "kind": "source_attachment",
                "relation": "enchanted_object",
                "required_card_type": "permanent",
                "schema_version": 2
            },
            "excluded": null,
            "schema_version": 2
        }));
        assert!(parse_choose_creature_type(6, &att_ok).is_ok());

        let att_bad = as_map(json!({
            "op": "choose_creature_type",
            "card": {
                "kind": "source_attachment",
                "relation": "equipped_object",
                "required_card_type": "permanent",
                "schema_version": 2
            },
            "excluded": null,
            "schema_version": 2
        }));
        assert!(parse_choose_creature_type(6, &att_bad).is_err());

        // PredicateChange exact 16-key envelope (Standardize + Mistform Wakecaster).
        let pred_ok = as_map(json!({
            "op": "choose_creature_type",
            "excluded": "wall",
            "predicate": {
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
                "types_all": ["creature"],
                "types_any": [],
                "zones": ["battlefield"]
            },
            "schema_version": 2
        }));
        assert!(parse_choose_creature_type(6, &pred_ok).is_ok());

        let pred_bad = as_map(json!({
            "op": "choose_creature_type",
            "excluded": null,
            "predicate": {"types_all": ["creature"]},
            "schema_version": 2
        }));
        assert!(parse_choose_creature_type(6, &pred_bad).is_err());

        // Whitespace-only excluded subtype must fail closed.
        let ws_excl = as_map(json!({
            "op": "choose_creature_type",
            "card": "$source.zone_object",
            "excluded": "   ",
            "schema_version": 2
        }));
        assert!(parse_choose_creature_type(6, &ws_excl).is_err());
    }

    #[test]
    fn test_choose_option_venture_valid_and_rejects() {
        let valid = as_map(json!({
            "op": "choose_option",
            "player": "$controller",
            "venture": {"mode": "ordinary", "schema_version": 1}
        }));
        let parsed = parse_choose_option_venture(6, &valid).expect("valid venture");
        assert_eq!(parsed.player, "$controller");
        assert_eq!(parsed.venture.mode, "ordinary");

        let bad_mode = as_map(json!({
            "op": "choose_option",
            "player": "$controller",
            "venture": {"mode": "initiative", "schema_version": 1}
        }));
        assert!(parse_choose_option_venture(6, &bad_mode).is_err());
    }

    #[test]
    fn test_monstrosity_fixed_and_dynamic_and_rejects() {
        let fixed = as_map(json!({
            "op": "fixed_self_counter_keyword_action",
            "source": "$source",
            "action": "monstrosity",
            "amount": 3
        }));
        assert_eq!(
            parse_monstrosity(6, &fixed).unwrap(),
            MonstrositySpec {
                source: "$source".into(),
                amount: MonstrosityAmountSpec::Fixed(3),
            }
        );

        let dynamic = as_map(json!({
            "op": "fixed_self_counter_keyword_action",
            "source": "$source",
            "action": "monstrosity",
            "amount": {
                "binding_id": "front:front:n2:quantity:x:controlled-creature-counter-monstrosity",
                "coefficient": 1,
                "kind": "public_query_effect_amount",
                "quantity": {"reduction": "total_counters"},
                "schema_version": 2
            }
        }));
        assert!(matches!(
            parse_monstrosity(6, &dynamic).unwrap().amount,
            MonstrosityAmountSpec::PublicQueryEffectAmount {
                coefficient: 1,
                schema_version: 2,
                ..
            }
        ));

        let zero = as_map(json!({
            "op": "fixed_self_counter_keyword_action",
            "source": "$source",
            "action": "monstrosity",
            "amount": 0
        }));
        assert!(parse_monstrosity(6, &zero).is_err());
    }

    #[test]
    fn test_schema_v6_gating_and_deny_unknown_fields() {
        let venture = as_map(json!({
            "op": "choose_option",
            "player": "$controller",
            "venture": {"mode": "ordinary", "schema_version": 1}
        }));
        assert!(parse_choose_option_venture(5, &venture).is_err());

        let mut venture_extra = venture;
        venture_extra.insert("extra".into(), json!(true));
        assert!(parse_choose_option_venture(6, &venture_extra).is_err());

        let monstrosity = as_map(json!({
            "op": "fixed_self_counter_keyword_action",
            "source": "$source",
            "action": "monstrosity",
            "amount": 4
        }));
        assert!(parse_monstrosity(5, &monstrosity).is_err());
        let mut mono_extra = monstrosity;
        mono_extra.insert("unexpected".into(), json!(1));
        assert!(parse_monstrosity(6, &mono_extra).is_err());

        assert!(
            serde_json::from_value::<VenturePayloadSpec>(json!({
                "mode": "ordinary",
                "schema_version": 1,
                "extra": 1
            }))
            .is_err()
        );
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
        use super::super::input::{AbilityIR, CardProgram, CardRecord};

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
