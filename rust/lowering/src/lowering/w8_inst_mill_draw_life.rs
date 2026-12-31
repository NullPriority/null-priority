//! W8_HOOKLIST:
//! Additive Wave 8G submodule for mill shape/target/count, targeted/context life
//! gain, and targeted/context draw lowering, strict typed specs, exact-key
//! validation, and schema-v6 gating.
//!
//! Mined from `np_project_v6_wave7_final/results.jsonl` joined with
//! `corpus_enriched_jsonl` across 4 blocker classes (102 card hits total):
//! 1. `mill shape or target binding is outside the closed LibraryInstruction contract` (28 cards)
//! 2. `mill count must be a positive u16` (25 cards)
//! 3. `life gain requires \`$controller\` and bounded target scope` (27 cards)
//! 4. `draw requires \`$controller\` and bounded target scope` (22 cards)
//!
//! Zero-compile additive standalone submodule: zero edits to existing files,
//! zero `todo!`/`unimplemented!`, zero card-name dispatch, strict
//! `#[serde(deny_unknown_fields)]` on every typed spec, and explicit
//! `schema_version >= 6` gating on every public parser/lowering entrypoint.
//!
//! ## Hook Sites
//! 1. Module registration in `rust/rules-runtime/src/game/lowering/mod.rs`:
//!    ```ignore
//!    mod w8_inst_mill_draw_life;
//!    ```
//!
//! 2. `rust/rules-runtime/src/game/lowering/instructions.rs` — `lower_gain_life` /
//!    life gain fallback (line ~1318, `life gain requires \`$controller\` and bounded target scope`):
//!    ```ignore
//!    match super::w8_inst_mill_draw_life::lower_life_gain_w8(ctx.schema_version, map, targets)? {
//!        super::w8_inst_mill_draw_life::MillDrawLifeOutcome::Lowered(op) => return Ok(op),
//!        super::w8_inst_mill_draw_life::MillDrawLifeOutcome::NeedsRuntimeVariant(diag) => {
//!            return Err(err(diag));
//!        }
//!    }
//!    ```
//!
//! 3. `rust/rules-runtime/src/game/lowering/instructions.rs` — `lower_draw`
//!    fallback (line ~1609, `draw requires \`$controller\` and bounded target scope`):
//!    ```ignore
//!    match super::w8_inst_mill_draw_life::lower_draw_w8(ctx.schema_version, map, targets)? {
//!        super::w8_inst_mill_draw_life::MillDrawLifeOutcome::Lowered(op) => return Ok(op),
//!        super::w8_inst_mill_draw_life::MillDrawLifeOutcome::NeedsRuntimeVariant(diag) => {
//!            return Err(err(diag));
//!        }
//!    }
//!    ```
//!
//! 4. `rust/rules-runtime/src/game/lowering/instructions.rs` — `lower_mill_base`
//!    fallback (line ~3959 `mill count must be a positive u16`, and lines ~3989 /
//!    ~3998 `mill shape or target binding is outside the closed LibraryInstruction contract`):
//!    ```ignore
//!    match super::w8_inst_mill_draw_life::lower_mill_w8(ctx.schema_version, map, targets)? {
//!        super::w8_inst_mill_draw_life::MillDrawLifeOutcome::Lowered(op) => return Ok(op),
//!        super::w8_inst_mill_draw_life::MillDrawLifeOutcome::NeedsRuntimeVariant(diag) => {
//!            return Err(err(diag));
//!        }
//!    }
//!    ```
//!
//! ## Mined Shape Breakdown
//! - Mill shape/target (28 cards):
//!   - `followup.kind == "filtered_public_mill_to_hand"` (sv=4)
//!   - `followup.kind == "play_committed_public_milled_cards_this_turn"` (sv=1)
//!   - `followup.kind == "choose_one_milled_land_to_hand_with_town_life"` (sv=1)
//!   - `followup.kind == "public_creature_card_tokens"` (sv=1)
//!   - `followup.public_permanent_recovery_version == 1`
//!   - `followup.kind == "mill_land_return_reflexive"` (sv=1)
//!   - `followup.kind == "optional_owned_land_after_mill"` (sv=1)
//!   - `player == "$target.current_controller.0"`
//!   - `players == "$targets"`
//!   - `player == "$context.defending_player"`
//! - Mill dynamic count (25 cards):
//!   - `half_quantity`, `public_query_effect_amount`, `scalar_effect_amount`,
//!     `cast_x_effect_amount`, `current_controller_life_effect_amount`,
//!     `mill_selected_player_graveyard_count`, `mill_opponent_current_hand_count`
//!   - Optional `followup: { schema_version: 1, token: ... }`
//! - Life gain (27 cards):
//!   - `player == "$target.0"` (fixed u32, `cast_x_effect_amount`, `public_query_effect_amount`)
//!   - `player == "$context.player"` (`scalar_effect_amount` with `hand_difference`)
//!   - `player == "$target_group.clause_0.0"` (fixed u32)
//!   - `player == "$controller"` (fixed u32)
//! - Draw (22 cards):
//!   - `player == "$context.player"` (fixed u32, `private: true`)
//!   - `player == "$context.controller"` / `"$context.previous_controller"` (fixed u32)
//!   - `player == "$target.0"` (`cast_x_effect_amount`, `public_query_effect_amount`,
//!     `half_quantity`, `target_player_public_query_amount`)
//!   - `player == "$target.current_controller.0"` (fixed u32)
//!   - `player == "$target_group.clause_0.0"` (fixed u32, `scalar_effect_amount`)
//!   - `player == "$controller"` (fixed u32)

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

use super::context::{LoweringResult, exact_bool, exact_str, exact_u16, exact_u32, err};
use _np_rules_native::game::artifacts::action_targets::TargetRequirement;
use _np_rules_native::game::artifacts::instruction::Operation;
use _np_rules_native::game::artifacts::recipient::RecipientRef;
use _np_rules_native::game::artifacts::{LibraryInstruction, MillPlayer};

// ---------------------------------------------------------------------------
// Constants
// ---------------------------------------------------------------------------

pub const MIN_W8_SCHEMA_VERSION: u16 = 6;
pub const OP_MILL: &str = "mill";
pub const OP_LIFE: &str = "life";
pub const OP_DRAW: &str = "draw";

// ---------------------------------------------------------------------------
// Outcome
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Eq, PartialEq)]
pub enum MillDrawLifeOutcome {
    /// Lowered cleanly onto an existing runtime `Operation`.
    Lowered(Operation),
    /// Strictly parsed and validated, awaiting runtime variant admission.
    NeedsRuntimeVariant(String),
}

// ---------------------------------------------------------------------------
// Shared Strict Helpers
// ---------------------------------------------------------------------------

fn require_w8_schema_version(schema_version: u16, label: &str) -> LoweringResult<()> {
    if schema_version < MIN_W8_SCHEMA_VERSION {
        return Err(err(format!(
            "{label} requires schema version {MIN_W8_SCHEMA_VERSION}+, got {schema_version}"
        )));
    }
    Ok(())
}

use super::context::require_exact_keys_in_label as require_exact_keys;

fn require_allowed_keys(
    map: &Map<String, Value>,
    required: &[&str],
    optional: &[&str],
    label: &str,
) -> LoweringResult<()> {
    for key in map.keys() {
        let k = key.as_str();
        if !required.contains(&k) && !optional.contains(&k) {
            return Err(err(format!("unexpected key `{key}` in {label}")));
        }
    }
    for key in required {
        if !map.contains_key(*key) {
            return Err(err(format!("missing required key `{key}` in {label}")));
        }
    }
    Ok(())
}

fn req_obj<'a>(
    map: &'a Map<String, Value>,
    key: &str,
    label: &str,
) -> LoweringResult<&'a Map<String, Value>> {
    map.get(key)
        .ok_or_else(|| err(format!("missing required key `{key}` in {label}")))?
        .as_object()
        .ok_or_else(|| err(format!("{label}.{key} must be a JSON object")))
}

fn req_str_field<'a>(
    map: &'a Map<String, Value>,
    key: &str,
    label: &str,
) -> LoweringResult<&'a str> {
    let val = map
        .get(key)
        .ok_or_else(|| err(format!("missing required key `{key}` in {label}")))?;
    exact_str(val, &format!("{label}.{key}"))
}

fn opt_str_field(
    map: &Map<String, Value>,
    key: &str,
    label: &str,
) -> LoweringResult<Option<String>> {
    match map.get(key) {
        None | Some(Value::Null) => Ok(None),
        Some(v) => Ok(Some(exact_str(v, &format!("{label}.{key}"))?.to_owned())),
    }
}

fn req_positive_u16_field(map: &Map<String, Value>, key: &str, label: &str) -> LoweringResult<u16> {
    let val = map
        .get(key)
        .ok_or_else(|| err(format!("missing required key `{key}` in {label}")))?;
    let n = exact_u16(val, &format!("{label}.{key}"))?;
    if n == 0 {
        return Err(err(format!("{label}.{key} must be a positive u16")));
    }
    Ok(n)
}

fn req_positive_u32_field(map: &Map<String, Value>, key: &str, label: &str) -> LoweringResult<u32> {
    let val = map
        .get(key)
        .ok_or_else(|| err(format!("missing required key `{key}` in {label}")))?;
    let n = exact_u32(val, &format!("{label}.{key}"))?;
    if n == 0 {
        return Err(err(format!("{label}.{key} must be a positive u32")));
    }
    Ok(n)
}

fn req_u16_field(map: &Map<String, Value>, key: &str, label: &str) -> LoweringResult<u16> {
    let val = map
        .get(key)
        .ok_or_else(|| err(format!("missing required key `{key}` in {label}")))?;
    exact_u16(val, &format!("{label}.{key}"))
}

fn is_single_player_target(targets: &[TargetRequirement]) -> bool {
    targets.len() == 1
        && matches!(
            targets[0],
            TargetRequirement::Player | TargetRequirement::OpponentPlayer
        )
}

// ---------------------------------------------------------------------------
// Shared Dynamic Amount Specs (strict #[serde(deny_unknown_fields)])
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case", deny_unknown_fields)]
pub struct HandDifferenceSpec {
    pub constant: u16,
    pub direction: String,
    pub schema_version: u16,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum DynamicAmountSpec {
    HalfQuantity {
        divisor: u16,
        rounding: String,
        schema_version: u16,
    },
    CastXEffectAmount {
        coefficient: u16,
        schema_version: u16,
    },
    CurrentControllerLifeEffectAmount {
        #[serde(default, skip_serializing_if = "Option::is_none")]
        binding_id: Option<String>,
        coefficient: u16,
        schema_version: u16,
    },
    PublicQueryEffectAmount {
        #[serde(default, skip_serializing_if = "Option::is_none")]
        binding_id: Option<String>,
        coefficient: u16,
        quantity: Value,
        schema_version: u16,
    },
    ScalarEffectAmount {
        #[serde(default, skip_serializing_if = "Option::is_none")]
        binding_id: Option<String>,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        characteristic: Option<String>,
        coefficient: u16,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        counter_name: Option<String>,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        hand_difference: Option<HandDifferenceSpec>,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        history_fact: Option<String>,
        origin: String,
        schema_version: u16,
    },
    TargetPlayerPublicQueryAmount {
        amount: Box<DynamicAmountSpec>,
        schema_version: u16,
        target_index: u16,
    },
    MillSelectedPlayerGraveyardCount {
        schema_version: u16,
    },
    MillOpponentCurrentHandCount {
        schema_version: u16,
    },
    SourceEntryXAmount {
        coefficient: u16,
        schema_version: u16,
    },
    SphinxDeclaredAttackCount {
        schema_version: u16,
    },
    MillUpkeepPlayerCurrentHandCount {
        schema_version: u16,
    },
}

fn parse_hand_difference_spec(value: &Value, label: &str) -> LoweringResult<HandDifferenceSpec> {
    let map = value
        .as_object()
        .ok_or_else(|| err(format!("{label} must be a JSON object")))?;
    require_exact_keys(map, &["constant", "direction", "schema_version"], label)?;
    let schema_version = req_positive_u16_field(map, "schema_version", label)?;
    if schema_version != 1 {
        return Err(err(format!("{label}.schema_version must be 1")));
    }
    let constant = req_u16_field(map, "constant", label)?;
    let direction = req_str_field(map, "direction", label)?.to_owned();
    if direction != "hand_minus_constant" && direction != "constant_minus_hand" {
        return Err(err(format!("unsupported {label}.direction `{direction}`")));
    }
    Ok(HandDifferenceSpec {
        constant,
        direction,
        schema_version,
    })
}

pub fn parse_dynamic_amount_spec(value: &Value, label: &str) -> LoweringResult<DynamicAmountSpec> {
    let map = value
        .as_object()
        .ok_or_else(|| err(format!("{label} must be a JSON object")))?;
    let kind = req_str_field(map, "kind", label)?;
    match kind {
        "half_quantity" => {
            require_exact_keys(
                map,
                &["kind", "divisor", "rounding", "schema_version"],
                label,
            )?;
            let divisor = req_positive_u16_field(map, "divisor", label)?;
            let rounding = req_str_field(map, "rounding", label)?.to_owned();
            if rounding != "up" && rounding != "down" {
                return Err(err(format!("unsupported {label}.rounding `{rounding}`")));
            }
            let schema_version = req_positive_u16_field(map, "schema_version", label)?;
            Ok(DynamicAmountSpec::HalfQuantity {
                divisor,
                rounding,
                schema_version,
            })
        }
        "cast_x_effect_amount" => {
            require_exact_keys(map, &["kind", "coefficient", "schema_version"], label)?;
            let coefficient = req_positive_u16_field(map, "coefficient", label)?;
            let schema_version = req_positive_u16_field(map, "schema_version", label)?;
            Ok(DynamicAmountSpec::CastXEffectAmount {
                coefficient,
                schema_version,
            })
        }
        "current_controller_life_effect_amount" => {
            require_allowed_keys(
                map,
                &["kind", "coefficient", "schema_version"],
                &["binding_id"],
                label,
            )?;
            let binding_id = opt_str_field(map, "binding_id", label)?;
            let coefficient = req_positive_u16_field(map, "coefficient", label)?;
            let schema_version = req_positive_u16_field(map, "schema_version", label)?;
            Ok(DynamicAmountSpec::CurrentControllerLifeEffectAmount {
                binding_id,
                coefficient,
                schema_version,
            })
        }
        "public_query_effect_amount" => {
            require_allowed_keys(
                map,
                &["kind", "coefficient", "quantity", "schema_version"],
                &["binding_id"],
                label,
            )?;
            let binding_id = opt_str_field(map, "binding_id", label)?;
            let coefficient = req_positive_u16_field(map, "coefficient", label)?;
            let quantity = map
                .get("quantity")
                .cloned()
                .ok_or_else(|| err(format!("missing required key `quantity` in {label}")))?;
            if !quantity.is_object() {
                return Err(err(format!("{label}.quantity must be a JSON object")));
            }
            let schema_version = req_positive_u16_field(map, "schema_version", label)?;
            Ok(DynamicAmountSpec::PublicQueryEffectAmount {
                binding_id,
                coefficient,
                quantity,
                schema_version,
            })
        }
        "scalar_effect_amount" => {
            require_allowed_keys(
                map,
                &["kind", "coefficient", "origin", "schema_version"],
                &[
                    "binding_id",
                    "characteristic",
                    "counter_name",
                    "hand_difference",
                    "history_fact",
                ],
                label,
            )?;
            let binding_id = opt_str_field(map, "binding_id", label)?;
            let characteristic = opt_str_field(map, "characteristic", label)?;
            let counter_name = opt_str_field(map, "counter_name", label)?;
            let history_fact = opt_str_field(map, "history_fact", label)?;
            let hand_difference = match map.get("hand_difference") {
                None | Some(Value::Null) => None,
                Some(v) => Some(parse_hand_difference_spec(
                    v,
                    &format!("{label}.hand_difference"),
                )?),
            };
            let coefficient = req_positive_u16_field(map, "coefficient", label)?;
            let origin = req_str_field(map, "origin", label)?.to_owned();
            let schema_version = req_positive_u16_field(map, "schema_version", label)?;
            Ok(DynamicAmountSpec::ScalarEffectAmount {
                binding_id,
                characteristic,
                coefficient,
                counter_name,
                hand_difference,
                history_fact,
                origin,
                schema_version,
            })
        }
        "target_player_public_query_amount" => {
            require_exact_keys(
                map,
                &["kind", "amount", "schema_version", "target_index"],
                label,
            )?;
            let amount_val = map
                .get("amount")
                .ok_or_else(|| err(format!("missing required key `amount` in {label}")))?;
            let amount = Box::new(parse_dynamic_amount_spec(
                amount_val,
                &format!("{label}.amount"),
            )?);
            let schema_version = req_positive_u16_field(map, "schema_version", label)?;
            let target_index = req_u16_field(map, "target_index", label)?;
            Ok(DynamicAmountSpec::TargetPlayerPublicQueryAmount {
                amount,
                schema_version,
                target_index,
            })
        }
        "mill_selected_player_graveyard_count" => {
            require_exact_keys(map, &["kind", "schema_version"], label)?;
            let schema_version = req_positive_u16_field(map, "schema_version", label)?;
            Ok(DynamicAmountSpec::MillSelectedPlayerGraveyardCount { schema_version })
        }
        "mill_opponent_current_hand_count" => {
            require_exact_keys(map, &["kind", "schema_version"], label)?;
            let schema_version = req_positive_u16_field(map, "schema_version", label)?;
            Ok(DynamicAmountSpec::MillOpponentCurrentHandCount { schema_version })
        }
        "source_entry_x_amount" => {
            require_exact_keys(map, &["kind", "coefficient", "schema_version"], label)?;
            let coefficient = req_positive_u16_field(map, "coefficient", label)?;
            let schema_version = req_positive_u16_field(map, "schema_version", label)?;
            Ok(DynamicAmountSpec::SourceEntryXAmount {
                coefficient,
                schema_version,
            })
        }
        "sphinx_declared_attack_count" => {
            require_exact_keys(map, &["kind", "schema_version"], label)?;
            let schema_version = req_positive_u16_field(map, "schema_version", label)?;
            Ok(DynamicAmountSpec::SphinxDeclaredAttackCount { schema_version })
        }
        "mill_upkeep_player_current_hand_count" => {
            require_exact_keys(map, &["kind", "schema_version"], label)?;
            let schema_version = req_positive_u16_field(map, "schema_version", label)?;
            Ok(DynamicAmountSpec::MillUpkeepPlayerCurrentHandCount { schema_version })
        }
        other => Err(err(format!("unsupported {label}.kind `{other}`"))),
    }
}

// ---------------------------------------------------------------------------
// 1 & 2. Mill Target / Shape / Followup / Count Specs
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case", deny_unknown_fields)]
pub enum MillTargetSpec {
    Controller,
    Target0,
    TargetCurrentController0,
    TargetsGroup,
    ContextDefendingPlayer,
    ContextPlayer,
    ContextTarget,
    SourceEnchantedPlayer,
    ScopeAllActivePlayers,
    ScopeControllerOpponents,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case", deny_unknown_fields)]
pub enum MillCountSpec {
    Fixed(u16),
    ContextAmount,
    Dynamic(DynamicAmountSpec),
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case", deny_unknown_fields)]
pub enum MillFollowupSpec {
    FilteredPublicMillToHand {
        count: u16,
        minimum: u16,
        maximum: u16,
        selector: String,
        schema_version: u16,
    },
    PlayCommittedPublicMilledCardsThisTurn {
        schema_version: u16,
    },
    ChooseOneMilledLandToHandWithTownLife {
        schema_version: u16,
    },
    PublicCreatureCardTokens {
        token: Value,
        schema_version: u16,
    },
    PublicPermanentRecovery {
        public_permanent_recovery_version: u16,
    },
    MillLandReturnReflexive {
        reflexive_program: Value,
        schema_version: u16,
    },
    OptionalOwnedLandAfterMill {
        schema_version: u16,
    },
    AttackChooseOneLandToHand {
        schema_version: u16,
    },
    RequiredOwnedCreatureAfterMill {
        schema_version: u16,
    },
    TokenAfterMill {
        token: Value,
        schema_version: u16,
    },
    ChooseOneCombatMilledCreatureToHand {
        schema_version: u16,
    },
    SphinxAttackMillCast {
        sphinx_attack_mill_cast_v1: u16,
    },
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case", deny_unknown_fields)]
pub struct MillInstructionSpec {
    pub target: MillTargetSpec,
    pub count: MillCountSpec,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub followup: Option<MillFollowupSpec>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub upkeep_hand_count_mill: Option<u16>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub enchanted_player_graveyard_mill_version: Option<u16>,
}

fn parse_mill_followup(map: &Map<String, Value>) -> LoweringResult<MillFollowupSpec> {
    let label = "mill.followup";
    if map.contains_key("public_permanent_recovery_version") {
        require_exact_keys(map, &["public_permanent_recovery_version"], label)?;
        let version = req_positive_u16_field(map, "public_permanent_recovery_version", label)?;
        return Ok(MillFollowupSpec::PublicPermanentRecovery {
            public_permanent_recovery_version: version,
        });
    }
    if map.contains_key("sphinx_attack_mill_cast_v1") {
        require_exact_keys(map, &["sphinx_attack_mill_cast_v1"], label)?;
        let version = req_positive_u16_field(map, "sphinx_attack_mill_cast_v1", label)?;
        if version != 1 {
            return Err(err("mill.followup.sphinx_attack_mill_cast_v1 must be 1"));
        }
        return Ok(MillFollowupSpec::SphinxAttackMillCast {
            sphinx_attack_mill_cast_v1: version,
        });
    }
    if !map.contains_key("kind") {
        require_exact_keys(map, &["schema_version", "token"], label)?;
        let schema_version = req_positive_u16_field(map, "schema_version", label)?;
        let token = map
            .get("token")
            .cloned()
            .ok_or_else(|| err("missing required key `token` in mill.followup"))?;
        if !token.is_object() {
            return Err(err("mill.followup.token must be a JSON object"));
        }
        return Ok(MillFollowupSpec::TokenAfterMill {
            token,
            schema_version,
        });
    }
    let kind = req_str_field(map, "kind", label)?;
    match kind {
        "filtered_public_mill_to_hand" => {
            require_exact_keys(
                map,
                &[
                    "kind",
                    "count",
                    "minimum",
                    "maximum",
                    "selector",
                    "schema_version",
                ],
                label,
            )?;
            let count = req_positive_u16_field(map, "count", label)?;
            let minimum = req_u16_field(map, "minimum", label)?;
            let maximum = req_positive_u16_field(map, "maximum", label)?;
            if minimum > maximum {
                return Err(err("mill.followup.minimum cannot exceed maximum"));
            }
            let selector = req_str_field(map, "selector", label)?.to_owned();
            let schema_version = req_positive_u16_field(map, "schema_version", label)?;
            Ok(MillFollowupSpec::FilteredPublicMillToHand {
                count,
                minimum,
                maximum,
                selector,
                schema_version,
            })
        }
        "play_committed_public_milled_cards_this_turn" => {
            require_exact_keys(map, &["kind", "schema_version"], label)?;
            Ok(MillFollowupSpec::PlayCommittedPublicMilledCardsThisTurn {
                schema_version: req_positive_u16_field(map, "schema_version", label)?,
            })
        }
        "choose_one_milled_land_to_hand_with_town_life" => {
            require_exact_keys(map, &["kind", "schema_version"], label)?;
            Ok(MillFollowupSpec::ChooseOneMilledLandToHandWithTownLife {
                schema_version: req_positive_u16_field(map, "schema_version", label)?,
            })
        }
        "public_creature_card_tokens" => {
            require_exact_keys(map, &["kind", "schema_version", "token"], label)?;
            let token = map
                .get("token")
                .cloned()
                .ok_or_else(|| err("missing required key `token` in mill.followup"))?;
            if !token.is_object() {
                return Err(err("mill.followup.token must be a JSON object"));
            }
            Ok(MillFollowupSpec::PublicCreatureCardTokens {
                token,
                schema_version: req_positive_u16_field(map, "schema_version", label)?,
            })
        }
        "mill_land_return_reflexive" => {
            require_exact_keys(map, &["kind", "reflexive_program", "schema_version"], label)?;
            let reflexive_program = map
                .get("reflexive_program")
                .cloned()
                .ok_or_else(|| err("missing required key `reflexive_program` in mill.followup"))?;
            if !reflexive_program.is_object() {
                return Err(err("mill.followup.reflexive_program must be a JSON object"));
            }
            Ok(MillFollowupSpec::MillLandReturnReflexive {
                reflexive_program,
                schema_version: req_positive_u16_field(map, "schema_version", label)?,
            })
        }
        "optional_owned_land_after_mill" => {
            require_exact_keys(map, &["kind", "schema_version"], label)?;
            Ok(MillFollowupSpec::OptionalOwnedLandAfterMill {
                schema_version: req_positive_u16_field(map, "schema_version", label)?,
            })
        }
        "attack_choose_one_land_to_hand" => {
            require_exact_keys(map, &["kind", "schema_version"], label)?;
            Ok(MillFollowupSpec::AttackChooseOneLandToHand {
                schema_version: req_positive_u16_field(map, "schema_version", label)?,
            })
        }
        "required_owned_creature_after_mill" => {
            require_exact_keys(map, &["kind", "schema_version"], label)?;
            Ok(MillFollowupSpec::RequiredOwnedCreatureAfterMill {
                schema_version: req_positive_u16_field(map, "schema_version", label)?,
            })
        }
        "choose_one_combat_milled_creature_to_hand" => {
            require_exact_keys(map, &["kind", "schema_version"], label)?;
            Ok(MillFollowupSpec::ChooseOneCombatMilledCreatureToHand {
                schema_version: req_positive_u16_field(map, "schema_version", label)?,
            })
        }
        other => Err(err(format!("unsupported mill.followup.kind `{other}`"))),
    }
}

pub fn parse_mill_spec(
    schema_version: u16,
    map: &Map<String, Value>,
) -> LoweringResult<MillInstructionSpec> {
    require_w8_schema_version(schema_version, "mill")?;
    require_allowed_keys(
        map,
        &["op", "count"],
        &[
            "player",
            "players",
            "scope",
            "followup",
            "upkeep_hand_count_mill",
            "enchanted_player_graveyard_mill_version",
        ],
        "mill",
    )?;
    if req_str_field(map, "op", "mill")? != OP_MILL {
        return Err(err("mill.op must be `mill`"));
    }

    let binding_count = usize::from(map.contains_key("player"))
        + usize::from(map.contains_key("players"))
        + usize::from(map.contains_key("scope"));
    if binding_count != 1 {
        return Err(err(
            "mill requires exactly one of `player`, `players`, or `scope`",
        ));
    }

    let target = if map.contains_key("player") {
        match req_str_field(map, "player", "mill")? {
            "$controller" => MillTargetSpec::Controller,
            "$target.0" => MillTargetSpec::Target0,
            "$target.current_controller.0" => MillTargetSpec::TargetCurrentController0,
            "$context.defending_player" => MillTargetSpec::ContextDefendingPlayer,
            "$context.player" => MillTargetSpec::ContextPlayer,
            "$context.target" => MillTargetSpec::ContextTarget,
            "$source.enchanted_player" => MillTargetSpec::SourceEnchantedPlayer,
            other => return Err(err(format!("unsupported mill.player `{other}`"))),
        }
    } else if map.contains_key("players") {
        match req_str_field(map, "players", "mill")? {
            "$targets" => MillTargetSpec::TargetsGroup,
            other => return Err(err(format!("unsupported mill.players `{other}`"))),
        }
    } else {
        match req_str_field(map, "scope", "mill")? {
            "all_active_players" => MillTargetSpec::ScopeAllActivePlayers,
            "controller_opponents" => MillTargetSpec::ScopeControllerOpponents,
            other => return Err(err(format!("unsupported mill.scope `{other}`"))),
        }
    };

    let upkeep_hand_count_mill = if map.contains_key("upkeep_hand_count_mill") {
        let v = req_positive_u16_field(map, "upkeep_hand_count_mill", "mill")?;
        if v != 1 {
            return Err(err("mill.upkeep_hand_count_mill must be 1"));
        }
        Some(v)
    } else {
        None
    };

    let enchanted_player_graveyard_mill_version =
        if map.contains_key("enchanted_player_graveyard_mill_version") {
            let v = req_positive_u16_field(map, "enchanted_player_graveyard_mill_version", "mill")?;
            if v != 1 {
                return Err(err(
                    "mill.enchanted_player_graveyard_mill_version must be 1",
                ));
            }
            Some(v)
        } else {
            None
        };

    let count_val = map
        .get("count")
        .ok_or_else(|| err("missing required key `count` in mill"))?;
    let count = if count_val.is_object() {
        MillCountSpec::Dynamic(parse_dynamic_amount_spec(count_val, "mill.count")?)
    } else if count_val.is_string() {
        match exact_str(count_val, "mill.count")? {
            "$context.amount" => MillCountSpec::ContextAmount,
            other => return Err(err(format!("unsupported mill.count `{other}`"))),
        }
    } else {
        let n = exact_u16(count_val, "mill.count")?;
        let allow_zero_sentinel = n == 0
            && target == MillTargetSpec::SourceEnchantedPlayer
            && enchanted_player_graveyard_mill_version == Some(1);
        if n == 0 && !allow_zero_sentinel {
            return Err(err("mill count must be a positive u16"));
        }
        MillCountSpec::Fixed(n)
    };

    let followup = if map.contains_key("followup") {
        Some(parse_mill_followup(req_obj(map, "followup", "mill")?)?)
    } else {
        None
    };

    Ok(MillInstructionSpec {
        target,
        count,
        followup,
        upkeep_hand_count_mill,
        enchanted_player_graveyard_mill_version,
    })
}

fn resolve_direct_mill_player(
    target: &MillTargetSpec,
    targets: &[TargetRequirement],
) -> Option<MillPlayer> {
    match target {
        MillTargetSpec::Controller if targets.is_empty() => Some(MillPlayer::Controller),
        MillTargetSpec::Target0 if is_single_player_target(targets) => {
            Some(MillPlayer::Target { slot: 0 })
        }
        MillTargetSpec::TargetCurrentController0 if targets.len() == 1 => {
            Some(MillPlayer::TargetCurrentController { slot: 0 })
        }
        MillTargetSpec::ContextDefendingPlayer if targets.is_empty() => {
            Some(MillPlayer::DefendingPlayer)
        }
        MillTargetSpec::ScopeAllActivePlayers if targets.is_empty() => Some(MillPlayer::AllActive),
        MillTargetSpec::ScopeControllerOpponents if targets.is_empty() => {
            Some(MillPlayer::Opponents)
        }
        _ => None,
    }
}

pub fn lower_mill_w8(
    schema_version: u16,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
) -> LoweringResult<MillDrawLifeOutcome> {
    let spec = parse_mill_spec(schema_version, map)?;
    if let (None, None, None) = (
        &spec.followup,
        &spec.upkeep_hand_count_mill,
        &spec.enchanted_player_graveyard_mill_version,
    ) {
        if let Some(player) = resolve_direct_mill_player(&spec.target, targets) {
            match &spec.count {
                MillCountSpec::Fixed(count) => {
                    return Ok(MillDrawLifeOutcome::Lowered(Operation::Library {
                        instruction: LibraryInstruction::Mill {
                            count: *count,
                            player,
                        },
                    }));
                }
                MillCountSpec::Dynamic(_) => {
                    if let Some(count_val) = map.get("count") {
                        if let Ok(amount) = super::quantities::lower_amount(count_val, schema_version)
                        {
                            return Ok(MillDrawLifeOutcome::Lowered(Operation::Library {
                                instruction: LibraryInstruction::MillAmount { amount, player },
                            }));
                        }
                    }
                }
                MillCountSpec::ContextAmount => {}
            }
        }
    }
    Ok(MillDrawLifeOutcome::NeedsRuntimeVariant(format!(
        "mill variant ({:?}, followup={}) requires LibraryInstruction::Mill dynamic/followup extension",
        spec.target,
        spec.followup.is_some()
    )))
}

// ---------------------------------------------------------------------------
// 3. Life Gain Specs
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case", deny_unknown_fields)]
pub enum LifeRecipientSpec {
    Controller,
    Target0,
    TargetGroupClause0,
    ContextPlayer,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case", deny_unknown_fields)]
pub enum LifeDeltaSpec {
    Fixed(u32),
    Dynamic(DynamicAmountSpec),
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case", deny_unknown_fields)]
pub struct LifeGainSpec {
    pub recipient: LifeRecipientSpec,
    pub delta: LifeDeltaSpec,
}

pub fn parse_life_gain_spec(
    schema_version: u16,
    map: &Map<String, Value>,
) -> LoweringResult<LifeGainSpec> {
    require_w8_schema_version(schema_version, "life")?;
    require_exact_keys(map, &["op", "player", "delta"], "life")?;
    if req_str_field(map, "op", "life")? != OP_LIFE {
        return Err(err("life.op must be `life`"));
    }

    let recipient = match req_str_field(map, "player", "life")? {
        "$controller" => LifeRecipientSpec::Controller,
        "$target.0" => LifeRecipientSpec::Target0,
        "$target_group.clause_0.0" => LifeRecipientSpec::TargetGroupClause0,
        "$context.player" => LifeRecipientSpec::ContextPlayer,
        other => return Err(err(format!("unsupported life.player `{other}`"))),
    };

    let delta_val = map
        .get("delta")
        .ok_or_else(|| err("missing required key `delta` in life"))?;
    let delta = if delta_val.is_object() {
        LifeDeltaSpec::Dynamic(parse_dynamic_amount_spec(delta_val, "life.delta")?)
    } else {
        LifeDeltaSpec::Fixed(req_positive_u32_field(map, "delta", "life")?)
    };

    Ok(LifeGainSpec { recipient, delta })
}

pub fn lower_life_gain_w8(
    schema_version: u16,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
) -> LoweringResult<MillDrawLifeOutcome> {
    let spec = parse_life_gain_spec(schema_version, map)?;
    if let (LifeRecipientSpec::Controller, LifeDeltaSpec::Fixed(amount)) =
        (&spec.recipient, &spec.delta)
    {
        if i32::try_from(*amount).is_ok() {
            return Ok(MillDrawLifeOutcome::Lowered(Operation::GainLife {
                amount: *amount,
            }));
        }
    }
    let _recipient_hint = match spec.recipient {
        LifeRecipientSpec::Controller => Some(RecipientRef::Controller),
        LifeRecipientSpec::Target0 if is_single_player_target(targets) => {
            Some(RecipientRef::AnnouncedTarget { slot: 0 })
        }
        LifeRecipientSpec::ContextPlayer => Some(RecipientRef::ContextPlayer),
        _ => None,
    };
    Ok(MillDrawLifeOutcome::NeedsRuntimeVariant(format!(
        "life gain variant ({:?}) requires GainLifeAmount recipient/amount admission",
        spec.recipient
    )))
}

// ---------------------------------------------------------------------------
// 4. Draw Specs
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case", deny_unknown_fields)]
pub enum DrawRecipientSpec {
    Controller,
    Target0,
    TargetCurrentController0,
    TargetGroupClause0,
    ContextPlayer,
    ContextController,
    ContextPreviousController,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case", deny_unknown_fields)]
pub enum DrawCountSpec {
    Fixed(u32),
    Dynamic(DynamicAmountSpec),
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case", deny_unknown_fields)]
pub struct DrawSpec {
    pub recipient: DrawRecipientSpec,
    pub count: DrawCountSpec,
    pub private: bool,
}

pub fn parse_draw_spec(schema_version: u16, map: &Map<String, Value>) -> LoweringResult<DrawSpec> {
    require_w8_schema_version(schema_version, "draw")?;
    require_exact_keys(map, &["op", "player", "count", "private"], "draw")?;
    if req_str_field(map, "op", "draw")? != OP_DRAW {
        return Err(err("draw.op must be `draw`"));
    }
    let private_val = map
        .get("private")
        .ok_or_else(|| err("missing required key `private` in draw"))?;
    let private = exact_bool(private_val, "draw.private")?;
    if !private {
        return Err(err("draw requires `private: true`"));
    }

    let recipient = match req_str_field(map, "player", "draw")? {
        "$controller" => DrawRecipientSpec::Controller,
        "$target.0" => DrawRecipientSpec::Target0,
        "$target.current_controller.0" => DrawRecipientSpec::TargetCurrentController0,
        "$target_group.clause_0.0" => DrawRecipientSpec::TargetGroupClause0,
        "$context.player" => DrawRecipientSpec::ContextPlayer,
        "$context.controller" => DrawRecipientSpec::ContextController,
        "$context.previous_controller" => DrawRecipientSpec::ContextPreviousController,
        other => return Err(err(format!("unsupported draw.player `{other}`"))),
    };

    let count_val = map
        .get("count")
        .ok_or_else(|| err("missing required key `count` in draw"))?;
    let count = if count_val.is_object() {
        DrawCountSpec::Dynamic(parse_dynamic_amount_spec(count_val, "draw.count")?)
    } else {
        DrawCountSpec::Fixed(req_positive_u32_field(map, "count", "draw")?)
    };

    Ok(DrawSpec {
        recipient,
        count,
        private,
    })
}

pub fn lower_draw_w8(
    schema_version: u16,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
) -> LoweringResult<MillDrawLifeOutcome> {
    let spec = parse_draw_spec(schema_version, map)?;
    if let DrawCountSpec::Fixed(amount) = spec.count {
        match spec.recipient {
            DrawRecipientSpec::Controller if targets.len() <= 1 => {
                return Ok(MillDrawLifeOutcome::Lowered(Operation::Draw { amount }));
            }
            DrawRecipientSpec::Target0 if is_single_player_target(targets) => {
                return Ok(MillDrawLifeOutcome::Lowered(Operation::DrawFor {
                    amount,
                    recipient: RecipientRef::AnnouncedTarget { slot: 0 },
                }));
            }
            _ => {}
        }
    }
    Ok(MillDrawLifeOutcome::NeedsRuntimeVariant(format!(
        "draw variant ({:?}) requires DrawFor/DrawAmount recipient admission",
        spec.recipient
    )))
}

// ---------------------------------------------------------------------------
// Focused Unit Tests
// ---------------------------------------------------------------------------

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    fn as_map(v: Value) -> Map<String, Value> {
        v.as_object().expect("json object").clone()
    }

    #[test]
    fn rejects_schema_version_below_6() {
        let mill = as_map(json!({ "op": "mill", "player": "$controller", "count": 2 }));
        let life = as_map(json!({ "op": "life", "player": "$target.0", "delta": 3 }));
        let draw = as_map(
            json!({ "op": "draw", "player": "$context.player", "count": 1, "private": true }),
        );

        assert!(parse_mill_spec(5, &mill).is_err());
        assert!(parse_life_gain_spec(5, &life).is_err());
        assert!(parse_draw_spec(5, &draw).is_err());
    }

    #[test]
    fn parses_mill_shape_followups_and_targets() {
        let filtered = as_map(json!({
            "op": "mill",
            "player": "$controller",
            "count": 4,
            "followup": {
                "kind": "filtered_public_mill_to_hand",
                "count": 4,
                "minimum": 0,
                "maximum": 1,
                "selector": "artifact, creature, or land",
                "schema_version": 4
            }
        }));
        let spec = parse_mill_spec(6, &filtered).expect("valid filtered mill");
        assert_eq!(spec.target, MillTargetSpec::Controller);
        assert_eq!(spec.count, MillCountSpec::Fixed(4));
        assert!(matches!(
            spec.followup,
            Some(MillFollowupSpec::FilteredPublicMillToHand { maximum: 1, .. })
        ));

        let current_ctrl = as_map(json!({
            "op": "mill",
            "player": "$target.current_controller.0",
            "count": 3
        }));
        let spec2 = parse_mill_spec(6, &current_ctrl).expect("valid current controller mill");
        assert_eq!(spec2.target, MillTargetSpec::TargetCurrentController0);

        let attack_land = as_map(json!({
            "op": "mill",
            "player": "$controller",
            "count": 3,
            "followup": { "kind": "attack_choose_one_land_to_hand", "schema_version": 2 }
        }));
        let spec3 = parse_mill_spec(6, &attack_land).expect("valid attack choose land mill");
        assert!(matches!(
            spec3.followup,
            Some(MillFollowupSpec::AttackChooseOneLandToHand { schema_version: 2 })
        ));

        let req_creature = as_map(json!({
            "op": "mill",
            "player": "$controller",
            "count": 4,
            "followup": { "kind": "required_owned_creature_after_mill", "schema_version": 1 }
        }));
        let spec4 =
            parse_mill_spec(6, &req_creature).expect("valid required owned creature mill");
        assert!(matches!(
            spec4.followup,
            Some(MillFollowupSpec::RequiredOwnedCreatureAfterMill { schema_version: 1 })
        ));
    }

    #[test]
    fn parses_mill_dynamic_counts_and_rejects_zero_or_unknown_keys() {
        let half = as_map(json!({
            "op": "mill",
            "player": "$target.0",
            "count": { "kind": "half_quantity", "divisor": 2, "rounding": "up", "schema_version": 1 }
        }));
        let spec = parse_mill_spec(6, &half).expect("valid half mill");
        assert!(matches!(
            spec.count,
            MillCountSpec::Dynamic(DynamicAmountSpec::HalfQuantity { divisor: 2, .. })
        ));

        let zero = as_map(json!({ "op": "mill", "player": "$controller", "count": 0 }));
        assert!(parse_mill_spec(6, &zero).is_err());

        let extra =
            as_map(json!({ "op": "mill", "player": "$controller", "count": 2, "extra": true }));
        assert!(parse_mill_spec(6, &extra).is_err());
    }

    #[test]
    fn parses_all_corpus_dynamic_mill_shapes_and_reports_missing_ast_variant() {
        let scalar = as_map(json!({
            "op": "mill",
            "player": "$context.target",
            "count": {
                "binding_id": null,
                "characteristic": null,
                "coefficient": 1,
                "history_fact": null,
                "kind": "scalar_effect_amount",
                "origin": "committed_event_amount",
                "schema_version": 1
            }
        }));
        let spec_scalar = parse_mill_spec(6, &scalar).expect("valid scalar mill");
        assert_eq!(spec_scalar.target, MillTargetSpec::ContextTarget);
        assert!(matches!(
            spec_scalar.count,
            MillCountSpec::Dynamic(DynamicAmountSpec::ScalarEffectAmount { coefficient: 1, .. })
        ));
        assert!(matches!(
            lower_mill_w8(6, &scalar, &[]).expect("outcome"),
            MillDrawLifeOutcome::NeedsRuntimeVariant(_)
        ));

        let public_query = as_map(json!({
            "op": "mill",
            "player": "$target.0",
            "count": {
                "binding_id": "front:front:n2:x:f4d5b4facf46de592437d0b6",
                "coefficient": 1,
                "kind": "public_query_effect_amount",
                "quantity": {
                    "controller_relation": "source_controller",
                    "exclude_source": false,
                    "kind": "live_battlefield_quantity",
                    "query": { "types_all": ["creature"], "zones": ["battlefield"] },
                    "schema_version": 1
                },
                "schema_version": 2
            }
        }));
        assert!(parse_mill_spec(6, &public_query).is_ok());

        let cast_x = as_map(json!({
            "op": "mill",
            "scope": "all_active_players",
            "count": { "coefficient": 1, "kind": "cast_x_effect_amount", "schema_version": 1 }
        }));
        assert!(parse_mill_spec(6, &cast_x).is_ok());

        let life_amt = as_map(json!({
            "op": "mill",
            "player": "$target.0",
            "count": {
                "binding_id": "life:7729aa4a16b17461f20c617e",
                "coefficient": 1,
                "kind": "current_controller_life_effect_amount",
                "schema_version": 1
            }
        }));
        assert!(parse_mill_spec(6, &life_amt).is_ok());

        let ctx_amt = as_map(json!({
            "op": "mill",
            "player": "$controller",
            "count": "$context.amount",
            "followup": { "kind": "choose_one_combat_milled_creature_to_hand", "schema_version": 1 }
        }));
        let spec_ctx = parse_mill_spec(6, &ctx_amt).expect("valid $context.amount mill");
        assert_eq!(spec_ctx.count, MillCountSpec::ContextAmount);
        assert!(matches!(
            spec_ctx.followup,
            Some(MillFollowupSpec::ChooseOneCombatMilledCreatureToHand { schema_version: 1 })
        ));

        let entry_x = as_map(json!({
            "op": "mill",
            "player": "$controller",
            "count": { "coefficient": 2, "kind": "source_entry_x_amount", "schema_version": 1 }
        }));
        assert!(parse_mill_spec(6, &entry_x).is_ok());

        let sphinx = as_map(json!({
            "op": "mill",
            "scope": "all_active_players",
            "count": { "kind": "sphinx_declared_attack_count", "schema_version": 1 },
            "followup": { "sphinx_attack_mill_cast_v1": 1 }
        }));
        assert!(parse_mill_spec(6, &sphinx).is_ok());
        assert!(matches!(
            lower_mill_w8(6, &sphinx, &[]).expect("outcome"),
            MillDrawLifeOutcome::NeedsRuntimeVariant(_)
        ));

        let upkeep_hand = as_map(json!({
            "op": "mill",
            "player": "$context.player",
            "count": { "kind": "mill_upkeep_player_current_hand_count", "schema_version": 1 },
            "upkeep_hand_count_mill": 1
        }));
        assert!(parse_mill_spec(6, &upkeep_hand).is_ok());

        let fraying = as_map(json!({
            "op": "mill",
            "player": "$source.enchanted_player",
            "count": 0,
            "enchanted_player_graveyard_mill_version": 1
        }));
        let spec_fraying = parse_mill_spec(6, &fraying).expect("valid Fraying Sanity sentinel");
        assert_eq!(spec_fraying.target, MillTargetSpec::SourceEnchantedPlayer);
        assert_eq!(spec_fraying.count, MillCountSpec::Fixed(0));

        // Zero count without the enchanted_player sentinel stays rejected.
        let bad_zero = as_map(json!({
            "op": "mill",
            "player": "$source.enchanted_player",
            "count": 0
        }));
        assert!(parse_mill_spec(6, &bad_zero).is_err());
    }

    #[test]
    fn lowers_fixed_defending_and_target_current_controller_mill() {
        let defending = as_map(json!({
            "op": "mill",
            "player": "$context.defending_player",
            "count": 3
        }));
        let lowered_def =
            lower_mill_w8(6, &defending, &[]).expect("defending player fixed mill lowers");
        assert_eq!(
            lowered_def,
            MillDrawLifeOutcome::Lowered(Operation::Library {
                instruction: LibraryInstruction::Mill {
                    count: 3,
                    player: MillPlayer::DefendingPlayer,
                },
            })
        );

        let cur_ctrl = as_map(json!({
            "op": "mill",
            "player": "$target.current_controller.0",
            "count": 2
        }));
        let lowered_ctrl = lower_mill_w8(6, &cur_ctrl, &[TargetRequirement::Creature])
            .expect("target current controller fixed mill lowers");
        assert_eq!(
            lowered_ctrl,
            MillDrawLifeOutcome::Lowered(Operation::Library {
                instruction: LibraryInstruction::Mill {
                    count: 2,
                    player: MillPlayer::TargetCurrentController { slot: 0 },
                },
            })
        );
    }

    #[test]
    fn lowers_dynamic_mill_amount_and_keeps_unrepresented_shapes_deferred() {
        let cast_x = as_map(json!({
            "op": "mill",
            "scope": "all_active_players",
            "count": { "coefficient": 1, "kind": "cast_x_effect_amount", "schema_version": 1 }
        }));
        let lowered_x = lower_mill_w8(6, &cast_x, &[]).expect("cast_x mill outcome");
        assert!(matches!(
            lowered_x,
            MillDrawLifeOutcome::Lowered(Operation::Library {
                instruction: LibraryInstruction::MillAmount {
                    player: MillPlayer::AllActive,
                    ..
                },
            })
        ));

        let half = as_map(json!({
            "op": "mill",
            "player": "$target.0",
            "count": { "kind": "half_quantity", "divisor": 2, "rounding": "up", "schema_version": 1 }
        }));
        assert!(matches!(
            lower_mill_w8(6, &half, &[TargetRequirement::Player]).expect("half mill outcome"),
            MillDrawLifeOutcome::NeedsRuntimeVariant(_)
        ));

        let ctx_amt = as_map(json!({
            "op": "mill",
            "player": "$controller",
            "count": "$context.amount"
        }));
        assert!(matches!(
            lower_mill_w8(6, &ctx_amt, &[]).expect("$context.amount mill outcome"),
            MillDrawLifeOutcome::NeedsRuntimeVariant(_)
        ));
    }

    #[test]
    fn parses_targeted_and_context_life_gain_specs() {
        let targeted = as_map(json!({
            "op": "life",
            "player": "$target.0",
            "delta": { "kind": "cast_x_effect_amount", "coefficient": 1, "schema_version": 1 }
        }));
        let spec = parse_life_gain_spec(6, &targeted).expect("valid targeted X life");
        assert_eq!(spec.recipient, LifeRecipientSpec::Target0);
        assert!(matches!(
            spec.delta,
            LifeDeltaSpec::Dynamic(DynamicAmountSpec::CastXEffectAmount { coefficient: 1, .. })
        ));

        let upkeep_hand = as_map(json!({
            "op": "life",
            "player": "$context.player",
            "delta": {
                "kind": "scalar_effect_amount",
                "binding_id": null,
                "characteristic": null,
                "coefficient": 1,
                "hand_difference": {
                    "constant": 4,
                    "direction": "hand_minus_constant",
                    "schema_version": 1
                },
                "history_fact": null,
                "origin": "upkeep_paper_hand_excess",
                "schema_version": 1
            }
        }));
        let spec2 = parse_life_gain_spec(6, &upkeep_hand).expect("valid hand diff life");
        assert_eq!(spec2.recipient, LifeRecipientSpec::ContextPlayer);

        let multi_target_ctrl = as_map(json!({
            "op": "life",
            "player": "$controller",
            "delta": 3
        }));
        let lowered = lower_life_gain_w8(
            6,
            &multi_target_ctrl,
            &[TargetRequirement::Creature, TargetRequirement::Creature],
        )
        .expect("controller life gain lowers with 2 targets");
        assert_eq!(
            lowered,
            MillDrawLifeOutcome::Lowered(Operation::GainLife { amount: 3 })
        );
    }

    #[test]
    fn parses_targeted_context_and_dynamic_draw_specs_and_requires_private() {
        let ctx_draw = as_map(json!({
            "op": "draw",
            "player": "$context.player",
            "count": 1,
            "private": true
        }));
        let spec = parse_draw_spec(6, &ctx_draw).expect("valid context draw");
        assert_eq!(spec.recipient, DrawRecipientSpec::ContextPlayer);
        assert_eq!(spec.count, DrawCountSpec::Fixed(1));
        assert!(spec.private);

        let non_private = as_map(json!({
            "op": "draw",
            "player": "$context.player",
            "count": 1,
            "private": false
        }));
        assert!(parse_draw_spec(6, &non_private).is_err());

        let dyn_target = as_map(json!({
            "op": "draw",
            "player": "$target.0",
            "count": { "kind": "half_quantity", "divisor": 2, "rounding": "up", "schema_version": 1 },
            "private": true
        }));
        let spec2 = parse_draw_spec(6, &dyn_target).expect("valid dynamic target draw");
        assert_eq!(spec2.recipient, DrawRecipientSpec::Target0);
    }
}
