//! `choose_creature_type` parsing and lowering.
//!
//! Extracted verbatim from `w8_inst_emblems_choice.rs`.

#![allow(dead_code)]

#[allow(unused_imports)]
use np_card_program::OperationValidateExt;
use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

use np_card_program::artifacts::action_targets::TargetRequirement;
use np_card_program::artifacts::instruction::{
    ChosenCreatureTypeResult, CreatureTypeAmount, CreatureTypeChoiceEffect,
    CreatureTypeTargetSet, Operation, RecipientRef,
};
use np_card_program::artifacts::{CardType, TokenDefinition};
use np_game_types::object::Zone;

use np_lowering_input::context::{
    LoweringContext, LoweringError, LoweringResult, exact_bool, exact_i32,
    exact_keys as has_exact_keys, exact_nonempty_str, exact_str, exact_str_list, exact_u16,
    require_v6_version as require_v6, require_version_one,
};

// ---------------------------------------------------------------------------
// Constants
// ---------------------------------------------------------------------------

pub const OP_CHOOSE_CREATURE_TYPE: &str = "choose_creature_type";

pub const REF_CONTROLLER: &str = "$controller";
pub const REF_TARGET_0: &str = "$target.0";
pub const REF_SOURCE_ZONE_OBJECT: &str = "$source.zone_object";

const MAX_CREATURE_TYPE_LEN: usize = 256;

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

fn parse_excluded_creature_type(value: &Value) -> LoweringResult<ExcludedCreatureType> {
    if value.is_null() {
        return Ok(ExcludedCreatureType::None);
    }
    let s = exact_nonempty_str(value, "choose_creature_type.excluded")?;
    if s.trim() != s
        || s.chars().count() > MAX_CREATURE_TYPE_LEN
        || s.chars().any(char::is_control)
    {
        return Err(LoweringError::native(
            "choose_creature_type.excluded must be trimmed, bounded, and free of control characters",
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
        let include_phased_out = exact_bool(
            require_field(
                predicate_obj,
                "include_phased_out",
                "choose_creature_type.predicate",
            )?,
            "choose_creature_type.predicate.include_phased_out",
        )?;
        if include_phased_out {
            return Err(LoweringError::native(
                "choose_creature_type.predicate.include_phased_out must be false",
            ));
        }
        for key in [
            "colors_all",
            "colors_any",
            "excluded_types",
            "keywords_all",
            "subtypes_all",
            "supertypes_all",
            "types_any",
        ] {
            let items = exact_str_list(
                require_field(predicate_obj, key, "choose_creature_type.predicate")?,
                "choose_creature_type.predicate list field",
            )?;
            if !items.is_empty() {
                return Err(LoweringError::native(format!(
                    "choose_creature_type.predicate.{key} must be empty"
                )));
            }
        }
        for key in ["exclude_ref", "known_to_actor", "owner", "tapped", "token"] {
            if !require_field(predicate_obj, key, "choose_creature_type.predicate")?.is_null() {
                return Err(LoweringError::native(format!(
                    "choose_creature_type.predicate.{key} must be null"
                )));
            }
        }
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

fn is_battlefield_creature_target(requirement: &TargetRequirement) -> bool {
    match requirement {
        TargetRequirement::Creature => true,
        TargetRequirement::Object { predicate } => {
            predicate.zones == [Zone::Battlefield]
                && (predicate.types_all.contains(&CardType::Creature)
                    || predicate.types_any == [CardType::Creature])
        }
        _ => false,
    }
}

/// Lower any validated corpus `choose_creature_type` instruction into `Operation::ChooseCreatureType`.
pub fn lower_choose_creature_type(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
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
        if matches!(
            spec,
            ChooseCreatureTypeSpec::CardChange {
                card: ChooseCreatureTypeCardRef::Target0,
                ..
            }
        ) && !is_battlefield_creature_target(&targets[0])
        {
            return Err(LoweringError::native(
                "choose_creature_type (`$target.0` card change) requires a battlefield creature target requirement",
            ));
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
                    let expected = serde_json::json!({"all":[
                        {"field":"source_attachment_target_ref","op":"eq","value":"$context.source"},
                        {"field":"target_kind","op":"eq","value":"player"},
                        {"field":"combat","op":"truthy","value":true}
                    ]});
                    if target_player_target0 || ctx.instruction_child_depth != 0 || ctx.current_mode.is_some()
                        || !ctx.current_ability.is_some_and(|ability|
                            ability.event == "damage.dealt" && ability.active_zone == "battlefield"
                                && ability.event_condition.as_ref() == Some(&expected)
                                && ability.effects.len() == 1 && ability.effects[0].as_object() == Some(map)
                                && ability.target_schema.is_none() && ability.modes.is_empty())
                        || !["choice.creature_type.controlled_creature_treasure",
                            "choice.creature_type.fixed_battlefield_result", "token.creation.fixed_definition",
                            "attachment.reference.current_or_lki", "trigger.event.normalized_damage",
                            "trigger.placement.apnap"].iter().all(|capability| ctx.has_capability(capability))
                    {
                        return Err(LoweringError::native("chosen-type Treasure requires its exact equipped combat hit"));
                    }
                    let token = np_lower_tokens::tokens::lower_predefined_treasure_token(
                        ctx,
                        derivatives,
                        &np_lower_cast_perms::cast_permissions::impulse::is_tapped_treasure_discover,
                    )?;
                    return Ok(Operation::ChooseCreatureType { excluded:None,
                        effect:CreatureTypeChoiceEffect::TreasureForControlledCreatures { token } });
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

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    fn as_map(v: Value) -> Map<String, Value> {
        v.as_object().cloned().expect("expected object")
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

        // Whitespace-only, untrimmed, or control-char excluded subtype must fail closed.
        for bad in ["   ", " wall", "wall ", "wa\nll"] {
            let ws_excl = as_map(json!({
                "op": "choose_creature_type",
                "card": "$source.zone_object",
                "excluded": bad,
                "schema_version": 2
            }));
            assert!(parse_choose_creature_type(6, &ws_excl).is_err());
        }

        // Non-default predicate fields or include_phased_out=true must fail closed.
        for (field, val) in [
            ("include_phased_out", json!(true)),
            ("colors_any", json!(["R"])),
            ("owner", json!("$controller")),
        ] {
            let mut pred_nondefault = json!({
                "op": "choose_creature_type",
                "excluded": null,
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
            });
            pred_nondefault["predicate"][field] = val;
            assert!(
                parse_choose_creature_type(6, &as_map(pred_nondefault)).is_err(),
                "expected reject for non-default predicate.{field}"
            );
        }
    }

    #[test]
    fn test_choose_creature_type_target0_requires_battlefield_creature() {
        use np_lowering_input::input::{CardProgram, CardRecord};
        use np_card_program::artifacts::ObjectPredicate;

        let record = CardRecord::default();
        let program = CardProgram::default();
        let ctx = LoweringContext::new(&record, &program, 6);
        let node = as_map(json!({
            "op": "choose_creature_type",
            "card": "$target.0",
            "excluded": "wall",
            "schema_version": 2
        }));
        let mut derivatives = Vec::new();
        assert!(
            lower_choose_creature_type(
                &ctx,
                &node,
                &[TargetRequirement::Creature],
                &mut derivatives,
            )
            .is_ok()
        );
        let creature_pred = TargetRequirement::Object {
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                types_any: vec![CardType::Creature],
                ..ObjectPredicate::default()
            },
        };
        assert!(
            lower_choose_creature_type(&ctx, &node, &[creature_pred], &mut derivatives).is_ok()
        );
        let unfiltered_permanent = TargetRequirement::Object {
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                ..ObjectPredicate::default()
            },
        };
        assert!(
            lower_choose_creature_type(&ctx, &node, &[unfiltered_permanent], &mut derivatives)
                .is_err()
        );
    }
}
