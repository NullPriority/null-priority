//! W8_HOOKLIST:
//! Additive Wave 8G zero-compile submodule for attacking-token destination choice
//! and connive instruction opcodes mined from `np_project_v6_wave7_final/results.jsonl`
//! and `corpus_enriched_jsonl`.
//!
//! 1. Module registration in `rust/rules-runtime/src/game/lowering/mod.rs`:
//!    ```ignore
//!    mod w8_inst_attack_tokens;
//!    ```
//!
//! 2. Hook sites in `rust/rules-runtime/src/game/lowering/instructions.rs`:
//!    - `OPCODE_TABLE`:
//!      * `("choose_fixed_attacking_token_destinations", super::w8_inst_attack_tokens::lower_choose_fixed_attacking_token_destinations),`
//!      * `("choose_myriad_token_destinations", super::w8_inst_attack_tokens::lower_choose_myriad_token_destinations),`
//!      * `("connive", super::w8_inst_attack_tokens::lower_connive),`
//!
//! 3. Overlap notes with existing additive modules (integrate ONE entry per opcode):
//!    - `choose_myriad_token_destinations`: `w8_s01_keywords.rs:679` also defines
//!      `MyriadTokenDestinationsSpec` / `lower_choose_myriad_token_destinations`.
//!      Consolidate to a single `OPCODE_TABLE` entry during integration.
//!    - `connive`: `w7_inst_misc_tail.rs:79` and `w9_combat_extra.rs:408` contain
//!      earlier fail-closed placeholders; this module adds strict
//!      `#[serde(deny_unknown_fields)]` typed specs and exact binding-pair checks.
//!    - `choose_fixed_attacking_token_destinations`: previously only mentioned in
//!      `w8_kindred_ext.rs:489` (`issue_summary`).
//!
//! 4. Corpus / Wave 7 counts and required runtime `Operation` deltas:
//!    - `choose_fixed_attacking_token_destinations` (CR 508.4):
//!      47 unique corpus oracle_ids (45 CL), 50 effect nodes, 39 choice refs;
//!      wave7: 47 matched (`solo_native`: 33, `shared_native`: 9,
//!      `card_level_native`: 4, `mixed_native_upstream`: 1, opcode-mentioning findings: 42).
//!      Needs `Operation::ChooseFixedAttackingTokenDestinations` supporting
//!      all 8 closed keysets (defined token vs copy-of-`$target.0`, optional
//!      `token_cleanup`, `opponent_scope`, `other_attacker_token_result`,
//!      `declared_defender_token`, `original_attacker`, `copy_exception`).
//!    - `choose_myriad_token_destinations` (CR 702.116a):
//!      28 unique corpus oracle_ids (28 CL), 29 effect nodes, 29 choice refs;
//!      wave7: 28 matched (`solo_native`: 16, `shared_native`: 10,
//!      `mixed_native_upstream`: 2, opcode-mentioning findings: 29).
//!      Needs `Operation::ChooseMyriadTokenDestinations` (optional token copy
//!      per other defending player + identity-pinned end-of-combat exile).
//!    - `connive` (CR 701.47):
//!      34 unique corpus oracle_ids (33 CL), 35 effect nodes, 0 choice refs;
//!      wave7: 34 matched (`solo_native`: 22, `shared_native`: 7,
//!      `card_level_native`: 1, `mixed_native_upstream`: 4, opcode-mentioning findings: 36).
//!      Needs `Operation::Connive { card, player, count }` (draw N, discard N,
//!      put a `+1/+1` counter on the conniving permanent for each nonland
//!      card discarded).
//!
//! Zero card-name dispatch, zero silent fallbacks, zero `todo!`, zero edits to existing files.

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

use crate::game::artifacts::action_targets::TargetRequirement;
use crate::game::artifacts::instruction::Operation;
use crate::game::artifacts::TokenDefinition;

use super::context::{
    LoweringContext, LoweringError, LoweringResult, exact_bool, exact_nonempty_str, exact_str,
    exact_str_list, exact_u16, exact_u32, require_version_one,
};

fn has_exact_keys(map: &serde_json::Map<String, serde_json::Value>, expected: &[&str]) -> bool {
    map.len() == expected.len() && expected.iter().all(|k| map.contains_key(*k))
}

// ============================================================================
// Constants & exact corpus key sets
// ============================================================================

pub const MIN_ATTACK_TOKENS_SCHEMA_VERSION: u16 = 6;

pub const OP_CHOOSE_FIXED_ATTACKING_TOKEN_DESTINATIONS: &str =
    "choose_fixed_attacking_token_destinations";
pub const OP_CHOOSE_MYRIAD_TOKEN_DESTINATIONS: &str = "choose_myriad_token_destinations";
pub const OP_CONNIVE: &str = "connive";

const CHOICE_REF_KEYS: &[&str] = &["effect_index", "operation"];

// All 8 closed `choose_fixed_attacking_token_destinations` effect-node keysets:
const FIXED_TOKEN_BASE_KEYS: &[&str] = &[
    "characteristics",
    "name",
    "op",
    "player",
    "quantity",
    "tapped",
    "token_entry_version",
];
const FIXED_TOKEN_CLEANUP_KEYS: &[&str] = &[
    "characteristics",
    "name",
    "op",
    "player",
    "quantity",
    "tapped",
    "token_cleanup",
    "token_entry_version",
];
const FIXED_TOKEN_OPPONENT_SCOPE_KEYS: &[&str] = &[
    "characteristics",
    "name",
    "op",
    "opponent_scope",
    "player",
    "quantity",
    "tapped",
    "token_entry_version",
];
const FIXED_TOKEN_OTHER_ATTACKER_KEYS: &[&str] = &[
    "characteristics",
    "name",
    "op",
    "other_attacker_token_result",
    "player",
    "quantity",
    "tapped",
    "token_entry_version",
];
const FIXED_TOKEN_DECLARED_DEFENDER_KEYS: &[&str] = &[
    "characteristics",
    "declared_defender_token",
    "name",
    "op",
    "opponent_scope",
    "player",
    "quantity",
    "tapped",
    "token_entry_version",
];
const FIXED_TOKEN_EQUIPPED_LEGENDARY_KEYS: &[&str] = &[
    "characteristics",
    "equipped_legendary_attack_token_version",
    "name",
    "op",
    "original_attacker",
    "player",
    "quantity",
    "tapped",
    "token_entry_version",
];
const FIXED_COPY_BASE_KEYS: &[&str] = &[
    "copy_of",
    "op",
    "player",
    "quantity",
    "tapped",
    "token_entry_version",
];
const FIXED_COPY_EXCEPTION_CLEANUP_KEYS: &[&str] = &[
    "copy_exception",
    "copy_of",
    "op",
    "player",
    "quantity",
    "tapped",
    "token_cleanup",
    "token_entry_version",
];

const CHAR_BASE_KEYS: &[&str] = &[
    "colors",
    "literal_token_name_version",
    "power",
    "toughness",
    "type_line",
];
const CHAR_KEYWORDS_KEYS: &[&str] = &[
    "colors",
    "keywords",
    "literal_token_name_version",
    "power",
    "toughness",
    "type_line",
];
const TOKEN_CLEANUP_KEYS: &[&str] = &["action", "kind", "schema_version", "timing"];
const OPPONENT_SCOPE_KEYS: &[&str] = &["destination", "schema_version"];
const OTHER_ATTACKER_RESULT_KEYS: &[&str] = &["metric", "schema_version"];
const ORIGINAL_ATTACKER_KEYS: &[&str] = &["kind", "relation", "required_card_type", "schema_version"];
const COPY_EXCEPTION_KEYS: &[&str] = &[
    "add_ability_fragments",
    "add_card_types",
    "add_keywords",
    "add_subtypes",
    "colors",
    "creature_subtypes",
    "power",
    "remove_legendary",
    "schema_version",
    "toughness",
];
const QUANTITY_SIMPLE_KEYS: &[&str] = &["kind", "schema_version"];
const QUANTITY_SCALAR_KEYS: &[&str] = &[
    "binding_id",
    "characteristic",
    "coefficient",
    "counter_name",
    "history_fact",
    "kind",
    "origin",
    "schema_version",
];
const QUANTITY_PUBLIC_QUERY_KEYS: &[&str] = &["coefficient", "kind", "quantity", "schema_version"];

// `choose_myriad_token_destinations` exact keyset:
const MYRIAD_KEYS: &[&str] = &[
    "copy_of",
    "copy_snapshot",
    "defending_player",
    "op",
    "player",
];

// `connive` exact keysets:
const CONNIVE_KEYS: &[&str] = &["card", "op", "player", "spec"];
const CONNIVE_SPEC_KEYS: &[&str] = &["count", "schema_version"];

// ============================================================================
// Shared validation helpers
// ============================================================================

fn require_schema_v6(schema_version: u16, opcode: &str) -> LoweringResult<()> {
    if schema_version < MIN_ATTACK_TOKENS_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "{opcode} requires schema_version >= {MIN_ATTACK_TOKENS_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    Ok(())
}

fn require_obj<'a>(value: &'a Value, label: &str) -> LoweringResult<&'a Map<String, Value>> {
    value
        .as_object()
        .ok_or_else(|| LoweringError::native(format!("{label} must be a JSON object")))
}

fn require_exact_keys_err(
    map: &Map<String, Value>,
    expected: &[&str],
    label: &str,
) -> LoweringResult<()> {
    if has_exact_keys(map, expected) {
        Ok(())
    } else {
        let mut actual: Vec<&str> = map.keys().map(String::as_str).collect();
        actual.sort_unstable();
        Err(LoweringError::native(format!(
            "{label} has unexpected key set {actual:?}; expected {expected:?}"
        )))
    }
}

fn require_allowed_token_entry_version(value: &Value, label: &str) -> LoweringResult<u16> {
    let v = exact_u16(value, label)?;
    match v {
        1 | 2 | 3 | 4 | 5 | 6 | 8 => Ok(v),
        _ => Err(LoweringError::native(format!(
            "{label} unsupported token_entry_version {v}"
        ))),
    }
}

// ============================================================================
// 1. choose_fixed_attacking_token_destinations (CR 508.4)
// ============================================================================

#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum FixedTokenPlayerRef {
    Controller,
    ContextController,
}

#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum TokenCleanupAction {
    Sacrifice,
    Exile,
}

#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum TokenCleanupTiming {
    NextEndStep,
    EndOfCombat,
}

#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CreatedTokenCleanupSpec {
    pub action: TokenCleanupAction,
    pub timing: TokenCleanupTiming,
    pub schema_version: u16,
}

#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum OpponentScopeDestination {
    OpponentPlayer,
    OpponentPlayerOrPlaneswalker,
}

#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct OpponentScopeSpec {
    pub destination: OpponentScopeDestination,
    pub schema_version: u16,
}

#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum OtherAttackerMetric {
    GreatestPower,
}

#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct OtherAttackerTokenResultSpec {
    pub metric: OtherAttackerMetric,
    pub schema_version: u16,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct OriginalAttackerSpec {
    pub kind: String,
    pub relation: String,
    pub required_card_type: String,
    pub schema_version: u16,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedTokenCharacteristicsSpec {
    pub colors: Vec<String>,
    pub keywords: Vec<String>,
    pub literal_token_name_version: u16,
    pub power: String,
    pub toughness: String,
    pub type_line: String,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CopyExceptionSpec {
    pub add_ability_fragments: Vec<Value>,
    pub add_card_types: Vec<String>,
    pub add_keywords: Vec<String>,
    pub add_subtypes: Vec<String>,
    pub colors: Option<Vec<String>>,
    pub creature_subtypes: Option<Vec<String>>,
    pub power: Option<String>,
    pub remove_legendary: bool,
    pub toughness: Option<String>,
    pub schema_version: u16,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(tag = "kind", rename_all = "snake_case")]
pub enum AttackingTokenQuantitySpec {
    Fixed {
        count: u32,
    },
    OpponentsAttackedThisTurn {
        schema_version: u16,
    },
    ControllerExperienceCounterCount {
        schema_version: u16,
    },
    ScalarEffectAmount {
        coefficient: u32,
        origin: String,
        counter_name: Option<String>,
        characteristic: Option<String>,
        binding_id: Option<String>,
        history_fact: Option<String>,
        schema_version: u16,
    },
    PublicQueryEffectAmount {
        coefficient: u32,
        quantity: Value,
        schema_version: u16,
    },
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AttackingTokenChoiceRef {
    pub effect_index: u32,
    pub operation: String,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(tag = "variant", rename_all = "snake_case")]
pub enum FixedAttackingTokenSource {
    DefinedToken {
        name: String,
        characteristics: FixedTokenCharacteristicsSpec,
    },
    CopyTarget {
        copy_of: String,
        copy_exception: Option<CopyExceptionSpec>,
    },
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedAttackingTokenDestinationsSpec {
    pub source: FixedAttackingTokenSource,
    pub player: FixedTokenPlayerRef,
    pub quantity: AttackingTokenQuantitySpec,
    pub tapped: bool,
    pub token_entry_version: u16,
    pub token_cleanup: Option<CreatedTokenCleanupSpec>,
    pub opponent_scope: Option<OpponentScopeSpec>,
    pub other_attacker_token_result: Option<OtherAttackerTokenResultSpec>,
    pub declared_defender_token: Option<u16>,
    pub equipped_legendary_attack_token_version: Option<u16>,
    pub original_attacker: Option<OriginalAttackerSpec>,
}

fn parse_player_ref(value: &Value, label: &str) -> LoweringResult<FixedTokenPlayerRef> {
    match exact_str(value, label)? {
        "$controller" => Ok(FixedTokenPlayerRef::Controller),
        "$context.controller" => Ok(FixedTokenPlayerRef::ContextController),
        other => Err(LoweringError::native(format!(
            "{label} unsupported player ref {other:?}"
        ))),
    }
}

fn parse_token_cleanup(value: &Value) -> LoweringResult<CreatedTokenCleanupSpec> {
    let map = require_obj(value, "token_cleanup")?;
    require_exact_keys_err(map, TOKEN_CLEANUP_KEYS, "token_cleanup")?;
    require_version_one(&map["schema_version"], "token_cleanup.schema_version")?;
    if exact_str(&map["kind"], "token_cleanup.kind")? != "created_token_cleanup" {
        return Err(LoweringError::native(
            "token_cleanup.kind must be \"created_token_cleanup\"",
        ));
    }
    let action = match exact_str(&map["action"], "token_cleanup.action")? {
        "sacrifice" => TokenCleanupAction::Sacrifice,
        "exile" => TokenCleanupAction::Exile,
        other => {
            return Err(LoweringError::native(format!(
                "token_cleanup.action unsupported value {other:?}"
            )));
        }
    };
    let timing = match exact_str(&map["timing"], "token_cleanup.timing")? {
        "next_end_step" => TokenCleanupTiming::NextEndStep,
        "end_of_combat" => TokenCleanupTiming::EndOfCombat,
        other => {
            return Err(LoweringError::native(format!(
                "token_cleanup.timing unsupported value {other:?}"
            )));
        }
    };
    Ok(CreatedTokenCleanupSpec {
        action,
        timing,
        schema_version: 1,
    })
}

fn parse_opponent_scope(value: &Value) -> LoweringResult<OpponentScopeSpec> {
    let map = require_obj(value, "opponent_scope")?;
    require_exact_keys_err(map, OPPONENT_SCOPE_KEYS, "opponent_scope")?;
    require_version_one(&map["schema_version"], "opponent_scope.schema_version")?;
    let destination = match exact_str(&map["destination"], "opponent_scope.destination")? {
        "opponent_player" => OpponentScopeDestination::OpponentPlayer,
        "opponent_player_or_planeswalker" => OpponentScopeDestination::OpponentPlayerOrPlaneswalker,
        other => {
            return Err(LoweringError::native(format!(
                "opponent_scope.destination unsupported value {other:?}"
            )));
        }
    };
    Ok(OpponentScopeSpec {
        destination,
        schema_version: 1,
    })
}

fn parse_other_attacker_result(value: &Value) -> LoweringResult<OtherAttackerTokenResultSpec> {
    let map = require_obj(value, "other_attacker_token_result")?;
    require_exact_keys_err(map, OTHER_ATTACKER_RESULT_KEYS, "other_attacker_token_result")?;
    require_version_one(
        &map["schema_version"],
        "other_attacker_token_result.schema_version",
    )?;
    let metric = match exact_str(&map["metric"], "other_attacker_token_result.metric")? {
        "greatest_power" => OtherAttackerMetric::GreatestPower,
        other => {
            return Err(LoweringError::native(format!(
                "other_attacker_token_result.metric unsupported value {other:?}"
            )));
        }
    };
    Ok(OtherAttackerTokenResultSpec {
        metric,
        schema_version: 1,
    })
}

fn parse_original_attacker(value: &Value) -> LoweringResult<OriginalAttackerSpec> {
    let map = require_obj(value, "original_attacker")?;
    require_exact_keys_err(map, ORIGINAL_ATTACKER_KEYS, "original_attacker")?;
    require_version_one(&map["schema_version"], "original_attacker.schema_version")?;
    let kind = exact_str(&map["kind"], "original_attacker.kind")?;
    let relation = exact_str(&map["relation"], "original_attacker.relation")?;
    let required_card_type = exact_str(
        &map["required_card_type"],
        "original_attacker.required_card_type",
    )?;
    if kind != "source_attachment" || relation != "equipped_object" || required_card_type != "creature"
    {
        return Err(LoweringError::native(
            "original_attacker must specify source_attachment / equipped_object / creature",
        ));
    }
    Ok(OriginalAttackerSpec {
        kind: kind.to_string(),
        relation: relation.to_string(),
        required_card_type: required_card_type.to_string(),
        schema_version: 1,
    })
}

fn parse_characteristics(value: &Value) -> LoweringResult<FixedTokenCharacteristicsSpec> {
    let map = require_obj(value, "characteristics")?;
    let has_keywords = if has_exact_keys(map, CHAR_BASE_KEYS) {
        false
    } else if has_exact_keys(map, CHAR_KEYWORDS_KEYS) {
        true
    } else {
        return Err(LoweringError::native(
            "choose_fixed_attacking_token_destinations.characteristics has unexpected key set",
        ));
    };
    require_version_one(
        &map["literal_token_name_version"],
        "characteristics.literal_token_name_version",
    )?;
    let colors = exact_str_list(&map["colors"], "characteristics.colors")?
        .into_iter()
        .map(str::to_string)
        .collect();
    let keywords = if has_keywords {
        exact_str_list(&map["keywords"], "characteristics.keywords")?
            .into_iter()
            .map(str::to_string)
            .collect()
    } else {
        Vec::new()
    };
    Ok(FixedTokenCharacteristicsSpec {
        colors,
        keywords,
        literal_token_name_version: 1,
        power: exact_nonempty_str(&map["power"], "characteristics.power")?.to_string(),
        toughness: exact_nonempty_str(&map["toughness"], "characteristics.toughness")?.to_string(),
        type_line: exact_nonempty_str(&map["type_line"], "characteristics.type_line")?.to_string(),
    })
}

fn parse_optional_str(value: &Value, label: &str) -> LoweringResult<Option<String>> {
    if value.is_null() {
        Ok(None)
    } else {
        Ok(Some(exact_str(value, label)?.to_string()))
    }
}

fn parse_optional_str_list(value: &Value, label: &str) -> LoweringResult<Option<Vec<String>>> {
    if value.is_null() {
        Ok(None)
    } else {
        Ok(Some(
            exact_str_list(value, label)?
                .into_iter()
                .map(str::to_string)
                .collect(),
        ))
    }
}

fn parse_copy_exception(value: &Value) -> LoweringResult<CopyExceptionSpec> {
    let map = require_obj(value, "copy_exception")?;
    require_exact_keys_err(map, COPY_EXCEPTION_KEYS, "copy_exception")?;
    require_version_one(&map["schema_version"], "copy_exception.schema_version")?;
    let add_ability_fragments = map["add_ability_fragments"]
        .as_array()
        .ok_or_else(|| LoweringError::native("copy_exception.add_ability_fragments must be an array"))?
        .clone();
    Ok(CopyExceptionSpec {
        add_ability_fragments,
        add_card_types: exact_str_list(&map["add_card_types"], "copy_exception.add_card_types")?
            .into_iter()
            .map(str::to_string)
            .collect(),
        add_keywords: exact_str_list(&map["add_keywords"], "copy_exception.add_keywords")?
            .into_iter()
            .map(str::to_string)
            .collect(),
        add_subtypes: exact_str_list(&map["add_subtypes"], "copy_exception.add_subtypes")?
            .into_iter()
            .map(str::to_string)
            .collect(),
        colors: parse_optional_str_list(&map["colors"], "copy_exception.colors")?,
        creature_subtypes: parse_optional_str_list(
            &map["creature_subtypes"],
            "copy_exception.creature_subtypes",
        )?,
        power: parse_optional_str(&map["power"], "copy_exception.power")?,
        remove_legendary: exact_bool(&map["remove_legendary"], "copy_exception.remove_legendary")?,
        toughness: parse_optional_str(&map["toughness"], "copy_exception.toughness")?,
        schema_version: 1,
    })
}

fn parse_quantity(value: &Value) -> LoweringResult<AttackingTokenQuantitySpec> {
    if value.is_u64() {
        let count = exact_u32(value, "quantity")?;
        if count == 0 {
            return Err(LoweringError::native("quantity must be >= 1"));
        }
        return Ok(AttackingTokenQuantitySpec::Fixed { count });
    }
    let map = require_obj(value, "quantity")?;
    let kind_val = map
        .get("kind")
        .ok_or_else(|| LoweringError::native("quantity is missing required key \"kind\""))?;
    let kind = exact_str(kind_val, "quantity.kind")?;
    match kind {
        "opponents_attacked_this_turn" => {
            require_exact_keys_err(map, QUANTITY_SIMPLE_KEYS, "quantity.opponents_attacked_this_turn")?;
            require_version_one(&map["schema_version"], "quantity.schema_version")?;
            Ok(AttackingTokenQuantitySpec::OpponentsAttackedThisTurn { schema_version: 1 })
        }
        "controller_experience_counter_count" => {
            require_exact_keys_err(
                map,
                QUANTITY_SIMPLE_KEYS,
                "quantity.controller_experience_counter_count",
            )?;
            require_version_one(&map["schema_version"], "quantity.schema_version")?;
            Ok(AttackingTokenQuantitySpec::ControllerExperienceCounterCount { schema_version: 1 })
        }
        "scalar_effect_amount" => {
            require_exact_keys_err(map, QUANTITY_SCALAR_KEYS, "quantity.scalar_effect_amount")?;
            let sv = exact_u16(&map["schema_version"], "quantity.schema_version")?;
            if sv != 2 {
                return Err(LoweringError::native(format!(
                    "quantity.scalar_effect_amount requires schema_version 2, got {sv}"
                )));
            }
            let coefficient = exact_u32(&map["coefficient"], "quantity.coefficient")?;
            if coefficient == 0 {
                return Err(LoweringError::native("quantity.coefficient must be >= 1"));
            }
            Ok(AttackingTokenQuantitySpec::ScalarEffectAmount {
                coefficient,
                origin: exact_nonempty_str(&map["origin"], "quantity.origin")?.to_string(),
                counter_name: parse_optional_str(&map["counter_name"], "quantity.counter_name")?,
                characteristic: parse_optional_str(
                    &map["characteristic"],
                    "quantity.characteristic",
                )?,
                binding_id: parse_optional_str(&map["binding_id"], "quantity.binding_id")?,
                history_fact: parse_optional_str(&map["history_fact"], "quantity.history_fact")?,
                schema_version: sv,
            })
        }
        "public_query_effect_amount" => {
            require_exact_keys_err(
                map,
                QUANTITY_PUBLIC_QUERY_KEYS,
                "quantity.public_query_effect_amount",
            )?;
            require_version_one(&map["schema_version"], "quantity.schema_version")?;
            let coefficient = exact_u32(&map["coefficient"], "quantity.coefficient")?;
            if coefficient == 0 {
                return Err(LoweringError::native("quantity.coefficient must be >= 1"));
            }
            let _inner = require_obj(&map["quantity"], "quantity.quantity")?;
            Ok(AttackingTokenQuantitySpec::PublicQueryEffectAmount {
                coefficient,
                quantity: map["quantity"].clone(),
                schema_version: 1,
            })
        }
        other => Err(LoweringError::native(format!(
            "quantity.kind unsupported value {other:?}"
        ))),
    }
}

/// Strictly validate a `choices[]` reference for either attacking-token opcode.
pub fn parse_attacking_token_choice_ref(
    map: &Map<String, Value>,
    expected_operation: &str,
    schema_version: u16,
) -> LoweringResult<AttackingTokenChoiceRef> {
    require_schema_v6(schema_version, expected_operation)?;
    require_exact_keys_err(map, CHOICE_REF_KEYS, "attacking_token_choice_ref")?;
    let operation = exact_str(&map["operation"], "choice_ref.operation")?;
    if operation != expected_operation {
        return Err(LoweringError::native(format!(
            "choice_ref.operation expected {expected_operation:?}, got {operation:?}"
        )));
    }
    Ok(AttackingTokenChoiceRef {
        effect_index: exact_u32(&map["effect_index"], "choice_ref.effect_index")?,
        operation: operation.to_string(),
    })
}

/// Strictly validate a `choose_fixed_attacking_token_destinations` effect node.
pub fn parse_fixed_attacking_token_destinations_spec(
    map: &Map<String, Value>,
    schema_version: u16,
) -> LoweringResult<FixedAttackingTokenDestinationsSpec> {
    require_schema_v6(schema_version, OP_CHOOSE_FIXED_ATTACKING_TOKEN_DESTINATIONS)?;

    let is_copy = has_exact_keys(map, FIXED_COPY_BASE_KEYS)
        || has_exact_keys(map, FIXED_COPY_EXCEPTION_CLEANUP_KEYS);
    let is_defined = has_exact_keys(map, FIXED_TOKEN_BASE_KEYS)
        || has_exact_keys(map, FIXED_TOKEN_CLEANUP_KEYS)
        || has_exact_keys(map, FIXED_TOKEN_OPPONENT_SCOPE_KEYS)
        || has_exact_keys(map, FIXED_TOKEN_OTHER_ATTACKER_KEYS)
        || has_exact_keys(map, FIXED_TOKEN_DECLARED_DEFENDER_KEYS)
        || has_exact_keys(map, FIXED_TOKEN_EQUIPPED_LEGENDARY_KEYS);

    if !is_copy && !is_defined {
        let mut actual: Vec<&str> = map.keys().map(String::as_str).collect();
        actual.sort_unstable();
        return Err(LoweringError::native(format!(
            "choose_fixed_attacking_token_destinations has unsupported key set {actual:?}"
        )));
    }

    if exact_str(&map["op"], "op")? != OP_CHOOSE_FIXED_ATTACKING_TOKEN_DESTINATIONS {
        return Err(LoweringError::native(
            "op must be \"choose_fixed_attacking_token_destinations\"",
        ));
    }

    let source = if is_copy {
        let copy_of = exact_str(&map["copy_of"], "copy_of")?;
        if copy_of != "$target.0" {
            return Err(LoweringError::native(format!(
                "choose_fixed_attacking_token_destinations.copy_of expected \"$target.0\", got {copy_of:?}"
            )));
        }
        let copy_exception = match map.get("copy_exception") {
            Some(v) => Some(parse_copy_exception(v)?),
            None => None,
        };
        FixedAttackingTokenSource::CopyTarget {
            copy_of: copy_of.to_string(),
            copy_exception,
        }
    } else {
        let name = exact_nonempty_str(&map["name"], "name")?.to_string();
        let characteristics = parse_characteristics(&map["characteristics"])?;
        FixedAttackingTokenSource::DefinedToken {
            name,
            characteristics,
        }
    };

    let player = parse_player_ref(&map["player"], "player")?;
    let quantity = parse_quantity(&map["quantity"])?;
    let tapped = exact_bool(&map["tapped"], "tapped")?;
    let token_entry_version =
        require_allowed_token_entry_version(&map["token_entry_version"], "token_entry_version")?;
    let token_cleanup = match map.get("token_cleanup") {
        Some(v) => Some(parse_token_cleanup(v)?),
        None => None,
    };
    let opponent_scope = match map.get("opponent_scope") {
        Some(v) => Some(parse_opponent_scope(v)?),
        None => None,
    };
    let other_attacker_token_result = match map.get("other_attacker_token_result") {
        Some(v) => Some(parse_other_attacker_result(v)?),
        None => None,
    };
    let declared_defender_token = match map.get("declared_defender_token") {
        Some(v) => {
            require_version_one(v, "declared_defender_token")?;
            Some(1)
        }
        None => None,
    };
    let equipped_legendary_attack_token_version =
        match map.get("equipped_legendary_attack_token_version") {
            Some(v) => {
                require_version_one(v, "equipped_legendary_attack_token_version")?;
                Some(1)
            }
            None => None,
        };
    let original_attacker = match map.get("original_attacker") {
        Some(v) => Some(parse_original_attacker(v)?),
        None => None,
    };

    Ok(FixedAttackingTokenDestinationsSpec {
        source,
        player,
        quantity,
        tapped,
        token_entry_version,
        token_cleanup,
        opponent_scope,
        other_attacker_token_result,
        declared_defender_token,
        equipped_legendary_attack_token_version,
        original_attacker,
    })
}

/// `OPCODE_TABLE`-compatible fail-closed handler for `choose_fixed_attacking_token_destinations`.
#[allow(dead_code)]
pub(super) fn lower_choose_fixed_attacking_token_destinations(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    _targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    let _spec = parse_fixed_attacking_token_destinations_spec(map, ctx.schema_version)?;
    Err(LoweringError::native(
        "choose_fixed_attacking_token_destinations (CR 508.4) validated cleanly, but no \
         `Operation::ChooseFixedAttackingTokenDestinations` variant exists in `artifacts/instruction.rs`",
    ))
}

// ============================================================================
// 2. choose_myriad_token_destinations (CR 702.116a)
// ============================================================================

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct MyriadTokenDestinationsSpec {
    pub copy_of: String,
    pub copy_snapshot: String,
    pub defending_player: String,
    pub player: String,
}

/// Strictly validate a `choose_myriad_token_destinations` effect node.
pub fn parse_myriad_token_destinations_spec(
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    schema_version: u16,
) -> LoweringResult<MyriadTokenDestinationsSpec> {
    require_schema_v6(schema_version, OP_CHOOSE_MYRIAD_TOKEN_DESTINATIONS)?;
    if !targets.is_empty() {
        return Err(LoweringError::native(
            "choose_myriad_token_destinations does not accept targets",
        ));
    }
    require_exact_keys_err(map, MYRIAD_KEYS, OP_CHOOSE_MYRIAD_TOKEN_DESTINATIONS)?;
    if exact_str(&map["op"], "myriad.op")? != OP_CHOOSE_MYRIAD_TOKEN_DESTINATIONS {
        return Err(LoweringError::native(
            "choose_myriad_token_destinations requires `op: \"choose_myriad_token_destinations\"`",
        ));
    }
    let copy_of = exact_str(&map["copy_of"], "myriad.copy_of")?;
    let copy_snapshot = exact_str(&map["copy_snapshot"], "myriad.copy_snapshot")?;
    let defending_player = exact_str(&map["defending_player"], "myriad.defending_player")?;
    let player = exact_str(&map["player"], "myriad.player")?;
    if copy_of != "$source"
        || copy_snapshot != "$context.myriad_copy_snapshot"
        || defending_player != "$context.defending_player"
        || player != "$controller"
    {
        return Err(LoweringError::native(
            "choose_myriad_token_destinations requires exact CR 702.116a bindings \
             (copy_of=$source, copy_snapshot=$context.myriad_copy_snapshot, \
             defending_player=$context.defending_player, player=$controller)",
        ));
    }
    Ok(MyriadTokenDestinationsSpec {
        copy_of: copy_of.to_string(),
        copy_snapshot: copy_snapshot.to_string(),
        defending_player: defending_player.to_string(),
        player: player.to_string(),
    })
}

/// `OPCODE_TABLE`-compatible fail-closed handler for `choose_myriad_token_destinations`.
#[allow(dead_code)]
pub(super) fn lower_choose_myriad_token_destinations(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    let _spec = parse_myriad_token_destinations_spec(map, targets, ctx.schema_version)?;
    Err(LoweringError::native(
        "choose_myriad_token_destinations (CR 702.116a) validated cleanly, but no \
         `Operation::ChooseMyriadTokenDestinations` variant exists in `artifacts/instruction.rs`",
    ))
}

// ============================================================================
// 3. connive (CR 701.47)
// ============================================================================

#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum ConniveBinding {
    Source,
    Target0,
}

#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ConniveInnerSpec {
    pub count: u32,
    pub schema_version: u16,
}

#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ConniveSpec {
    pub binding: ConniveBinding,
    pub spec: ConniveInnerSpec,
}

/// Strictly validate a `connive` effect node.
pub fn parse_connive_spec(
    map: &Map<String, Value>,
    schema_version: u16,
) -> LoweringResult<ConniveSpec> {
    require_schema_v6(schema_version, OP_CONNIVE)?;
    require_exact_keys_err(map, CONNIVE_KEYS, OP_CONNIVE)?;
    if exact_str(&map["op"], "connive.op")? != OP_CONNIVE {
        return Err(LoweringError::native(
            "connive requires `op: \"connive\"`",
        ));
    }
    let card = exact_str(&map["card"], "connive.card")?;
    let player = exact_str(&map["player"], "connive.player")?;
    let binding = match (card, player) {
        ("$source", "$source.connive_controller") => ConniveBinding::Source,
        ("$target.0", "$target.current_controller.0") => ConniveBinding::Target0,
        _ => {
            return Err(LoweringError::native(format!(
                "connive requires paired binding ($source/$source.connive_controller or \
                 $target.0/$target.current_controller.0), got ({card:?}, {player:?})"
            )));
        }
    };
    let spec_map = require_obj(&map["spec"], "connive.spec")?;
    require_exact_keys_err(spec_map, CONNIVE_SPEC_KEYS, "connive.spec")?;
    require_version_one(&spec_map["schema_version"], "connive.spec.schema_version")?;
    let count = exact_u32(&spec_map["count"], "connive.spec.count")?;
    if count == 0 {
        return Err(LoweringError::native("connive.spec.count must be >= 1"));
    }
    Ok(ConniveSpec {
        binding,
        spec: ConniveInnerSpec {
            count,
            schema_version: 1,
        },
    })
}

/// `OPCODE_TABLE`-compatible fail-closed handler for `connive`.
#[allow(dead_code)]
pub(super) fn lower_connive(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    _targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    let _spec = parse_connive_spec(map, ctx.schema_version)?;
    Err(LoweringError::native(
        "connive (CR 701.47) validated cleanly, but no `Operation::Connive` variant exists \
         in `artifacts/instruction.rs` (needs draw N, discard N, +1/+1 counter per nonland discarded)",
    ))
}

// ============================================================================
// Focused unit tests (5 tests)
// ============================================================================

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    fn as_map(value: &Value) -> &Map<String, Value> {
        value.as_object().expect("fixture must be a JSON object")
    }

    #[test]
    fn fixed_attacking_token_base_and_cleanup_validate() {
        let base = json!({
            "op": "choose_fixed_attacking_token_destinations",
            "name": "Demon Token",
            "player": "$controller",
            "quantity": 1,
            "tapped": true,
            "token_entry_version": 1,
            "token_cleanup": {
                "action": "sacrifice",
                "kind": "created_token_cleanup",
                "schema_version": 1,
                "timing": "next_end_step"
            },
            "characteristics": {
                "colors": ["B"],
                "keywords": ["Flying"],
                "literal_token_name_version": 1,
                "power": "5",
                "toughness": "5",
                "type_line": "Token Creature — Demon"
            }
        });
        let spec = parse_fixed_attacking_token_destinations_spec(as_map(&base), 6)
            .expect("valid fixed attacking token spec");
        assert!(spec.tapped);
        assert_eq!(spec.token_entry_version, 1);
        assert_eq!(
            spec.token_cleanup.unwrap().action,
            TokenCleanupAction::Sacrifice
        );

        // Schema version gate
        assert!(parse_fixed_attacking_token_destinations_spec(as_map(&base), 5).is_err());

        // Unknown key rejected
        let mut extra = base.clone();
        extra["unexpected"] = json!(true);
        assert!(parse_fixed_attacking_token_destinations_spec(as_map(&extra), 6).is_err());
    }

    #[test]
    fn fixed_attacking_token_copy_and_choice_ref_validate() {
        let copy_node = json!({
            "op": "choose_fixed_attacking_token_destinations",
            "copy_of": "$target.0",
            "player": "$controller",
            "quantity": 1,
            "tapped": true,
            "token_entry_version": 8,
            "token_cleanup": {
                "action": "sacrifice",
                "kind": "created_token_cleanup",
                "schema_version": 1,
                "timing": "next_end_step"
            },
            "copy_exception": {
                "add_ability_fragments": [],
                "add_card_types": [],
                "add_keywords": [],
                "add_subtypes": ["illusion"],
                "colors": null,
                "creature_subtypes": null,
                "power": null,
                "remove_legendary": true,
                "schema_version": 1,
                "toughness": null
            }
        });
        let parsed = parse_fixed_attacking_token_destinations_spec(as_map(&copy_node), 6)
            .expect("valid copy_of attacking token spec");
        assert!(matches!(
            parsed.source,
            FixedAttackingTokenSource::CopyTarget {
                copy_exception: Some(_),
                ..
            }
        ));

        let choice_ref = json!({
            "effect_index": 0,
            "operation": "choose_fixed_attacking_token_destinations"
        });
        let cref = parse_attacking_token_choice_ref(
            as_map(&choice_ref),
            OP_CHOOSE_FIXED_ATTACKING_TOKEN_DESTINATIONS,
            6,
        )
        .expect("valid choice ref");
        assert_eq!(cref.effect_index, 0);
    }

    #[test]
    fn fixed_attacking_token_dynamic_quantity_and_equipped_variant() {
        let dynamic = json!({
            "op": "choose_fixed_attacking_token_destinations",
            "name": "Spirit Token",
            "player": "$controller",
            "quantity": {
                "kind": "opponents_attacked_this_turn",
                "schema_version": 1
            },
            "tapped": true,
            "token_entry_version": 1,
            "equipped_legendary_attack_token_version": 1,
            "original_attacker": {
                "kind": "source_attachment",
                "relation": "equipped_object",
                "required_card_type": "creature",
                "schema_version": 1
            },
            "characteristics": {
                "colors": ["W"],
                "keywords": ["Flying"],
                "literal_token_name_version": 1,
                "power": "1",
                "toughness": "1",
                "type_line": "Token Creature — Spirit"
            }
        });
        let spec = parse_fixed_attacking_token_destinations_spec(as_map(&dynamic), 6)
            .expect("valid equipped dynamic attacking token");
        assert_eq!(
            spec.quantity,
            AttackingTokenQuantitySpec::OpponentsAttackedThisTurn { schema_version: 1 }
        );
        assert_eq!(spec.equipped_legendary_attack_token_version, Some(1));
    }

    #[test]
    fn myriad_token_destinations_exact_bindings_and_gating() {
        let valid = json!({
            "op": "choose_myriad_token_destinations",
            "copy_of": "$source",
            "copy_snapshot": "$context.myriad_copy_snapshot",
            "defending_player": "$context.defending_player",
            "player": "$controller"
        });
        let spec = parse_myriad_token_destinations_spec(as_map(&valid), &[], 6)
            .expect("valid myriad spec");
        assert_eq!(spec.copy_of, "$source");
        assert_eq!(spec.player, "$controller");

        // Reject schema < 6
        assert!(parse_myriad_token_destinations_spec(as_map(&valid), &[], 5).is_err());

        // Reject mismatched binding
        let mut bad = valid.clone();
        bad["copy_of"] = json!("$target.0");
        assert!(parse_myriad_token_destinations_spec(as_map(&bad), &[], 6).is_err());
    }

    #[test]
    fn connive_paired_bindings_and_exact_spec_keys() {
        let source_form = json!({
            "op": "connive",
            "card": "$source",
            "player": "$source.connive_controller",
            "spec": { "count": 1, "schema_version": 1 }
        });
        let target_form = json!({
            "op": "connive",
            "card": "$target.0",
            "player": "$target.current_controller.0",
            "spec": { "count": 1, "schema_version": 1 }
        });
        assert_eq!(
            parse_connive_spec(as_map(&source_form), 6).unwrap().binding,
            ConniveBinding::Source
        );
        assert_eq!(
            parse_connive_spec(as_map(&target_form), 6).unwrap().binding,
            ConniveBinding::Target0
        );

        // Reject cross-paired card/player
        let mismatched = json!({
            "op": "connive",
            "card": "$source",
            "player": "$target.current_controller.0",
            "spec": { "count": 1, "schema_version": 1 }
        });
        assert!(parse_connive_spec(as_map(&mismatched), 6).is_err());

        // Reject schema < 6
        assert!(parse_connive_spec(as_map(&source_form), 5).is_err());

        // Reject count == 0
        let zero_count = json!({
            "op": "connive",
            "card": "$source",
            "player": "$source.connive_controller",
            "spec": { "count": 0, "schema_version": 1 }
        });
        assert!(parse_connive_spec(as_map(&zero_count), 6).is_err());
    }
}
