//! W8_HOOKLIST:
//!   In `lowering/mod.rs`:
//!     pub mod w8_inst_misc_v6;
//!   In `lowering/instructions.rs`:
//!     - `lower_counter_unless_pay` (~line 5731, replacing/extending line 5741
//!       `counter_unless_pay requires a V6 resolving spell targeting a spell`):
//!       call `super::w8_inst_misc_v6::parse_counter_unless_pay_v6(ctx, map)?`
//!     - `EFFECT_HANDLERS` dispatch table (~lines 139-156):
//!       add `("remove_counters", ...)` calling `super::w8_inst_misc_v6::parse_remove_counters_v6(ctx, map)?`
//!       and `("copy_until_end_of_turn", ...)` calling `super::w8_inst_misc_v6::parse_copy_until_end_of_turn_v6(ctx, map)?`
//!     - `lower_put_card_from_hand_base` (~line 4923, fallback before line 4974
//!       `put_card_from_hand requires controller's hand land query`):
//!       call `super::w8_inst_misc_v6::parse_put_card_from_hand_v6(ctx, map)?`
//!     - `lower_grant_cast_permission_base` (~line 5902, fallback before line 5921
//!       `unsupported grant_cast_permission instruction shape`):
//!       call `super::w8_inst_misc_v6::parse_grant_cast_permission_v6(ctx, map)?`
//!     - `lower_offer_draw` (~line 5178, fallback before line 5188
//!       `offer_draw requires an untargeted V5+ self-death trigger`):
//!       call `super::w8_inst_misc_v6::parse_offer_draw_v6(ctx, map)?`
//!     - `lower_move_public_zone_set_base` (~line 5007, fallback before line 5014
//!       `move_public_zone_set requires V6 and no targets`):
//!       call `super::w8_inst_misc_v6::parse_move_public_zone_set_v6(ctx, map)?`
//!   In `lowering/delayed_trigger.rs`:
//!     - Line 255 (`if map.contains_key("next_cast_copy")`, replacing deferred error on line 257):
//!       call `super::w8_inst_misc_v6::parse_next_cast_copy_v6(ctx, map)?`
//!
//! Wave 8H additive zero-compile submodule (`w8h_05_inst_misc_v6`) covering 8 deferred
//! instruction families mined from `np_project_v6_wave7_final/results.jsonl` and
//! `corpus_enriched_jsonl`:
//! - `counter_unless_pay` (20 unique refused cards / 22 occ; `schema_version: 2`,
//!   exact mana cost dict `{B, C, G, GENERIC, R, U, W}`, `$target.0` /
//!   `$target_group.clause_0.0` stack target)
//! - `remove_counters` (22 unique refused cards / 28 occ; `-1/-1`, `depletion`,
//!   `lore`, `+1/+1`, `charge`, `intervention`, `-2/-2`, `shell`, `point`, `ice`)
//! - `copy_until_end_of_turn` (17 unique refused cards / 30 occ; versioned self-copy,
//!   creature-copy-set, controlled-artifact, linked-entry-vehicle, graveyard-exile,
//!   named-copy, land-self-copy, persistent-public, and persistent-self-copy-trigger variants)
//! - `put_card_from_hand` (17 unique refused cards / 17 occ; `$controller`, `tapped`,
//!   16-key base query and 22-key extended query)
//! - `grant_cast_permission` (15 unique refused cards / 16 occ; `temporary_cast_timing`,
//!   `artifact_graveyard_cast_version`, `controlled_subtype_death_cast`,
//!   `one_owned_graveyard_creature_cast`, `library_top_life_play_turn`,
//!   `loyalty_graveyard_cast` + `source_sacrifice_graveyard_cast_version`)
//! - `offer_draw` (16 unique refused cards / 16 occ; `event_optional_draw_version` 1..=10,
//!   base optional draw, `tempt_draw_token_version` 2..=3, `cast_participant`,
//!   `life_reward`/`reward_controller`, `protected_player`)
//! - `move_public_zone_set` (15 unique refused cards / 16 occ; `set` with 8/9 exact keys
//!   plus optional `followup` `{effect, query, schema_version}`)
//! - `delayed_trigger` with `next_cast_copy` (18 unique refused cards / 37 occ;
//!   `schema_version` 1..=2, `scope`, `copies`, `maximum_mana_value`)
//!
//! Zero shortcuts, zero `todo!()` / `unimplemented!()`, zero card-name dispatch,
//! zero silent fallbacks. Does NOT modify any existing file.

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

use super::context::{
    LoweringContext, LoweringError, LoweringResult, allow_keys, exact_bool, exact_nonempty_str,
    exact_str, exact_str_list, exact_u16, exact_u32, has_exact_keys, require_keys,
};

/// Minimum card-program `schema_version` required for all Wave 8H misc-v6 instruction specs.
pub const MIN_MISC_V6_SCHEMA_VERSION: u16 = 6;

const MANA_COST_KEYS: &[&str] = &["B", "C", "G", "GENERIC", "R", "U", "W"];

const COUNTER_UNLESS_PAY_KEYS: &[&str] = &["cost", "op", "player", "schema_version", "stack"];

const REMOVE_COUNTERS_BASE_KEYS: &[&str] = &["amount", "card", "counter", "op", "source"];
const REMOVE_COUNTERS_ALLOWED_KEYS: &[&str] = &[
    "amount",
    "card",
    "counter",
    "first_main_charge_removal_mana_version",
    "op",
    "source",
    "upkeep_source_power_counter_balance",
];

const COPY_UNTIL_EOT_ALLOWED_KEYS: &[&str] = &[
    "controlled_artifact_copy_version",
    "copy_exception",
    "first_main_named_copy_version",
    "graveyard_exile_copy_version",
    "land_self_copy_version",
    "linked_entry_vehicle_copy",
    "model",
    "name",
    "op",
    "persistent_public_copy_version",
    "persistent_self_copy_trigger_version",
    "recipient",
    "retained_color_upkeep_copy_version",
    "scope",
    "source",
    "target",
    "temp_self_copy_exception_version",
    "temporary_creature_copy_set_version",
    "temporary_self_copy_version",
];

const PUT_CARD_FROM_HAND_KEYS: &[&str] = &["op", "player", "query", "tapped"];

const HAND_QUERY_BASE_KEYS: &[&str] = &[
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

const HAND_QUERY_EXTENDED_KEYS: &[&str] = &[
    "colorless",
    "colors_all",
    "colors_any",
    "controller",
    "exclude_ref",
    "excluded_controllers",
    "excluded_subtypes",
    "excluded_types",
    "include_phased_out",
    "keywords_all",
    "known_to_actor",
    "minimum_color_count",
    "owner",
    "state_predicate",
    "subtypes_all",
    "subtypes_any",
    "supertypes_all",
    "tapped",
    "token",
    "types_all",
    "types_any",
    "zones",
];

const GRANT_CAST_PERM_TIMING_KEYS: &[&str] =
    &["op", "player", "schema_version", "temporary_cast_timing"];
const GRANT_CAST_PERM_TIMING_PRED_KEYS: &[&str] = &[
    "op",
    "player",
    "predicate",
    "schema_version",
    "temporary_cast_timing",
];
const GRANT_CAST_PERM_ARTIFACT_GY_KEYS: &[&str] = &[
    "artifact_graveyard_cast_version",
    "card",
    "op",
    "owned_only",
    "source",
    "types_any",
    "zone",
];
const GRANT_CAST_PERM_SUBTYPE_DEATH_KEYS: &[&str] = &[
    "binding_id",
    "controlled_subtype_death_cast",
    "op",
    "player",
    "schema_version",
];
const GRANT_CAST_PERM_ONE_OWNED_GY_CREATURE_KEYS: &[&str] =
    &["one_owned_graveyard_creature_cast", "op", "player"];
const GRANT_CAST_PERM_LIB_TOP_LIFE_KEYS: &[&str] = &[
    "library_top_life_play_turn",
    "op",
    "player",
    "schema_version",
];
const GRANT_CAST_PERM_LOYALTY_GY_KEYS: &[&str] = &[
    "card",
    "loyalty_graveyard_cast",
    "op",
    "player",
    "source_sacrifice_graveyard_cast_version",
    "types_any",
    "zone",
];

const OFFER_DRAW_BASE_KEYS: &[&str] = &["count", "drawer", "op", "player", "private"];
const OFFER_DRAW_EVENT_KEYS: &[&str] = &[
    "count",
    "drawer",
    "event_optional_draw_version",
    "op",
    "player",
    "private",
];
const OFFER_DRAW_TEMPT_KEYS: &[&str] = &[
    "beneficiary",
    "op",
    "tempt_draw_token_version",
    "token",
];
const OFFER_DRAW_CAST_PARTICIPANT_KEYS: &[&str] = &[
    "cast_participant",
    "count",
    "event_optional_draw_version",
    "op",
    "private",
];
const OFFER_DRAW_CAST_PARTICIPANT_TOKEN_KEYS: &[&str] = &[
    "cast_participant",
    "count",
    "event_optional_draw_version",
    "op",
    "private",
    "token",
];
const OFFER_DRAW_LIFE_REWARD_KEYS: &[&str] = &[
    "count",
    "event_optional_draw_version",
    "life_reward",
    "op",
    "private",
    "reward_controller",
];
const OFFER_DRAW_PROTECTED_PLAYER_KEYS: &[&str] = &[
    "count",
    "event_optional_draw_version",
    "op",
    "private",
    "protected_player",
];
const DAMAGE_DEALER_INFO_KEYS: &[&str] = &["kind", "schema_version"];

const MOVE_PUBLIC_ZONE_SET_BASE_KEYS: &[&str] = &["op", "set", "source"];
const MOVE_PUBLIC_ZONE_SET_FOLLOWUP_KEYS: &[&str] = &["followup", "op", "set", "source"];
const MOVE_SET_BASE_KEYS: &[&str] = &[
    "destination",
    "exclude_source",
    "origin",
    "query",
    "relation_axis",
    "schema_version",
    "seat_relation",
    "target_seat",
];
const MOVE_SET_SAME_NAME_KEYS: &[&str] = &[
    "destination",
    "exclude_source",
    "origin",
    "query",
    "relation_axis",
    "same_name_target",
    "schema_version",
    "seat_relation",
    "target_seat",
];
const MOVE_SET_TARGET_SEATS_KEYS: &[&str] = &[
    "destination",
    "exclude_source",
    "origin",
    "query",
    "relation_axis",
    "schema_version",
    "seat_relation",
    "target_seat",
    "target_seats",
];
const MOVE_FOLLOWUP_KEYS: &[&str] = &["effect", "query", "schema_version"];

const DELAYED_TRIGGER_NCC_KEYS: &[&str] = &["controller", "next_cast_copy", "op"];
const NEXT_CAST_COPY_KEYS: &[&str] = &[
    "copies",
    "maximum_mana_value",
    "schema_version",
    "scope",
];

fn require_v6(ctx: &LoweringContext<'_>, op: &str) -> LoweringResult<()> {
    if ctx.schema_version < MIN_MISC_V6_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "{op} requires card schema_version >= {MIN_MISC_V6_SCHEMA_VERSION}, got {}",
            ctx.schema_version
        )));
    }
    Ok(())
}

fn require_op<'a>(
    map: &'a Map<String, Value>,
    expected_op: &str,
) -> LoweringResult<&'a str> {
    let raw = map
        .get("op")
        .ok_or_else(|| LoweringError::native(format!("missing required key \"op\" for {expected_op}")))?;
    let op = exact_str(raw, "op")?;
    if op != expected_op {
        return Err(LoweringError::native(format!(
            "expected op {expected_op:?}, got {op:?}"
        )));
    }
    Ok(op)
}

fn has_key_set(map: &Map<String, Value>, expected: &[&str]) -> bool {
    map.len() == expected.len() && expected.iter().all(|k| map.contains_key(*k))
}

fn parse_optional_str(value: &Value, label: &str) -> LoweringResult<Option<String>> {
    if value.is_null() {
        Ok(None)
    } else {
        Ok(Some(exact_nonempty_str(value, label)?.to_string()))
    }
}

fn parse_string_vec(value: &Value, label: &str) -> LoweringResult<Vec<String>> {
    Ok(exact_str_list(value, label)?
        .into_iter()
        .map(ToOwned::to_owned)
        .collect())
}

// ---------------------------------------------------------------------------
// 1. counter_unless_pay
// ---------------------------------------------------------------------------

/// Exact 7-symbol mana payment map for `counter_unless_pay`.
#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ManaPaymentMapSpec {
    #[serde(rename = "B")]
    pub black: u16,
    #[serde(rename = "C")]
    pub colorless: u16,
    #[serde(rename = "G")]
    pub green: u16,
    #[serde(rename = "GENERIC")]
    pub generic: u16,
    #[serde(rename = "R")]
    pub red: u16,
    #[serde(rename = "U")]
    pub blue: u16,
    #[serde(rename = "W")]
    pub white: u16,
}

/// Strict typed spec for `op: "counter_unless_pay"` (`schema_version: 2`).
#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CounterUnlessPayV6Spec {
    pub schema_version: u16,
    pub player: String,
    pub stack: String,
    pub cost: ManaPaymentMapSpec,
}

pub fn is_counter_unless_pay_v6(map: &Map<String, Value>) -> bool {
    map.get("op").and_then(Value::as_str) == Some("counter_unless_pay")
        && has_key_set(map, COUNTER_UNLESS_PAY_KEYS)
}

pub fn parse_counter_unless_pay_v6(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
) -> LoweringResult<CounterUnlessPayV6Spec> {
    require_v6(ctx, "counter_unless_pay")?;
    require_op(map, "counter_unless_pay")?;
    let val = Value::Object(map.clone());
    has_exact_keys(&val, COUNTER_UNLESS_PAY_KEYS, "counter_unless_pay")?;

    let schema_version = exact_u16(&map["schema_version"], "counter_unless_pay.schema_version")?;
    if schema_version != 2 {
        return Err(LoweringError::native(format!(
            "counter_unless_pay.schema_version must be 2, got {schema_version}"
        )));
    }
    let player = exact_nonempty_str(&map["player"], "counter_unless_pay.player")?.to_string();
    let stack = exact_nonempty_str(&map["stack"], "counter_unless_pay.stack")?.to_string();
    if !((player == "$target.current_controller.0" && stack == "$target.0")
        || (player == "$target_group.clause_0.current_controller.0"
            && stack == "$target_group.clause_0.0"))
    {
        return Err(LoweringError::native(format!(
            "counter_unless_pay player/stack binding mismatch: player={player:?}, stack={stack:?}"
        )));
    }

    let cost_obj = has_exact_keys(&map["cost"], MANA_COST_KEYS, "counter_unless_pay.cost")?;
    let cost = ManaPaymentMapSpec {
        black: exact_u16(&cost_obj["B"], "counter_unless_pay.cost.B")?,
        colorless: exact_u16(&cost_obj["C"], "counter_unless_pay.cost.C")?,
        green: exact_u16(&cost_obj["G"], "counter_unless_pay.cost.G")?,
        generic: exact_u16(&cost_obj["GENERIC"], "counter_unless_pay.cost.GENERIC")?,
        red: exact_u16(&cost_obj["R"], "counter_unless_pay.cost.R")?,
        blue: exact_u16(&cost_obj["U"], "counter_unless_pay.cost.U")?,
        white: exact_u16(&cost_obj["W"], "counter_unless_pay.cost.W")?,
    };
    Ok(CounterUnlessPayV6Spec {
        schema_version,
        player,
        stack,
        cost,
    })
}

// ---------------------------------------------------------------------------
// 2. remove_counters
// ---------------------------------------------------------------------------

/// Optional version tag on `remove_counters`.
#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields, rename_all = "snake_case")]
pub enum RemoveCountersVariant {
    Standard,
    FirstMainChargeRemovalManaV1,
    UpkeepSourcePowerCounterBalanceV1,
}

/// Strict typed spec for `op: "remove_counters"`.
#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct RemoveCountersV6Spec {
    pub amount: u32,
    pub card: String,
    pub counter: String,
    pub source: String,
    pub variant: RemoveCountersVariant,
}

pub fn is_remove_counters_v6(map: &Map<String, Value>) -> bool {
    map.get("op").and_then(Value::as_str) == Some("remove_counters")
}

pub fn parse_remove_counters_v6(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
) -> LoweringResult<RemoveCountersV6Spec> {
    require_v6(ctx, "remove_counters")?;
    require_op(map, "remove_counters")?;
    let val = Value::Object(map.clone());
    require_keys(&val, REMOVE_COUNTERS_BASE_KEYS, "remove_counters")?;
    allow_keys(&val, REMOVE_COUNTERS_ALLOWED_KEYS, "remove_counters")?;

    let amount = exact_u32(&map["amount"], "remove_counters.amount")?;
    if amount == 0 {
        return Err(LoweringError::native(
            "remove_counters.amount must be positive",
        ));
    }
    let card = exact_nonempty_str(&map["card"], "remove_counters.card")?.to_string();
    if card != "$source.zone_object" && card != "$target.0" {
        return Err(LoweringError::native(format!(
            "remove_counters.card must be \"$source.zone_object\" or \"$target.0\", got {card:?}"
        )));
    }
    let counter = exact_nonempty_str(&map["counter"], "remove_counters.counter")?.to_string();
    let source = exact_nonempty_str(&map["source"], "remove_counters.source")?.to_string();
    if source != "$source" {
        return Err(LoweringError::native(format!(
            "remove_counters.source must be \"$source\", got {source:?}"
        )));
    }

    let has_charge = map.contains_key("first_main_charge_removal_mana_version");
    let has_balance = map.contains_key("upkeep_source_power_counter_balance");
    let variant = match (has_charge, has_balance) {
        (false, false) => RemoveCountersVariant::Standard,
        (true, false) => {
            let v = exact_u16(
                &map["first_main_charge_removal_mana_version"],
                "remove_counters.first_main_charge_removal_mana_version",
            )?;
            if v != 1 {
                return Err(LoweringError::native(format!(
                    "first_main_charge_removal_mana_version must be 1, got {v}"
                )));
            }
            RemoveCountersVariant::FirstMainChargeRemovalManaV1
        }
        (false, true) => {
            let v = exact_u16(
                &map["upkeep_source_power_counter_balance"],
                "remove_counters.upkeep_source_power_counter_balance",
            )?;
            if v != 1 {
                return Err(LoweringError::native(format!(
                    "upkeep_source_power_counter_balance must be 1, got {v}"
                )));
            }
            RemoveCountersVariant::UpkeepSourcePowerCounterBalanceV1
        }
        (true, true) => {
            return Err(LoweringError::native(
                "remove_counters cannot set both first_main_charge_removal_mana_version and upkeep_source_power_counter_balance",
            ));
        }
    };

    Ok(RemoveCountersV6Spec {
        amount,
        card,
        counter,
        source,
        variant,
    })
}

// ---------------------------------------------------------------------------
// 3. copy_until_end_of_turn
// ---------------------------------------------------------------------------

/// Discriminated variant for `op: "copy_until_end_of_turn"`.
#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields, tag = "kind", rename_all = "snake_case")]
pub enum CopyUntilEotVariant {
    TemporaryCreatureCopySet { version: u16, scope: String, target: String },
    TemporarySelfCopy { version: u16, source: String, target: String, copy_exception: Option<Value> },
    TempSelfCopyException { version: u16, source: String, target: String, copy_exception: Value },
    ControlledArtifactCopy { version: u16, model: String, recipient: String },
    LinkedEntryVehicleCopy { version: u16, source: String },
    GraveyardExileCopy { version: u16, source: String, target: String },
    FirstMainNamedCopy { version: u16, name: String, source: String, target: String },
    LandSelfCopy { version: u16, source: String, target: String },
    PersistentPublicCopy { version: u16, model: String, recipient: String },
    PersistentSelfCopyTrigger { version: u16, name: Option<String>, source: String, target: String },
    RetainedColorUpkeepCopy { version: u16, raw: Value },
}

/// Strict typed spec for `op: "copy_until_end_of_turn"`.
#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CopyUntilEndOfTurnV6Spec {
    pub variant: CopyUntilEotVariant,
}

pub fn is_copy_until_end_of_turn_v6(map: &Map<String, Value>) -> bool {
    map.get("op").and_then(Value::as_str) == Some("copy_until_end_of_turn")
}

pub fn parse_copy_until_end_of_turn_v6(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
) -> LoweringResult<CopyUntilEndOfTurnV6Spec> {
    require_v6(ctx, "copy_until_end_of_turn")?;
    require_op(map, "copy_until_end_of_turn")?;
    let val = Value::Object(map.clone());
    allow_keys(&val, COPY_UNTIL_EOT_ALLOWED_KEYS, "copy_until_end_of_turn")?;

    let variant = if map.contains_key("temporary_creature_copy_set_version") {
        has_exact_keys(
            &val,
            &["op", "scope", "target", "temporary_creature_copy_set_version"],
            "copy_until_end_of_turn.temporary_creature_copy_set",
        )?;
        let version = exact_u16(
            &map["temporary_creature_copy_set_version"],
            "temporary_creature_copy_set_version",
        )?;
        if !matches!(version, 1 | 2) {
            return Err(LoweringError::native(format!(
                "temporary_creature_copy_set_version must be 1 or 2, got {version}"
            )));
        }
        CopyUntilEotVariant::TemporaryCreatureCopySet {
            version,
            scope: exact_nonempty_str(&map["scope"], "copy_until_end_of_turn.scope")?.to_string(),
            target: exact_nonempty_str(&map["target"], "copy_until_end_of_turn.target")?.to_string(),
        }
    } else if map.contains_key("temporary_self_copy_version") {
        let with_exc = map.contains_key("copy_exception");
        let keys: &[&str] = if with_exc {
            &[
                "copy_exception",
                "op",
                "source",
                "target",
                "temporary_self_copy_version",
            ]
        } else {
            &["op", "source", "target", "temporary_self_copy_version"]
        };
        has_exact_keys(&val, keys, "copy_until_end_of_turn.temporary_self_copy")?;
        let version = exact_u16(&map["temporary_self_copy_version"], "temporary_self_copy_version")?;
        if !matches!(version, 1 | 3 | 5) {
            return Err(LoweringError::native(format!(
                "temporary_self_copy_version must be 1, 3, or 5, got {version}"
            )));
        }
        CopyUntilEotVariant::TemporarySelfCopy {
            version,
            source: exact_nonempty_str(&map["source"], "copy_until_end_of_turn.source")?.to_string(),
            target: exact_nonempty_str(&map["target"], "copy_until_end_of_turn.target")?.to_string(),
            copy_exception: map.get("copy_exception").cloned(),
        }
    } else if map.contains_key("temp_self_copy_exception_version") {
        has_exact_keys(
            &val,
            &[
                "copy_exception",
                "op",
                "source",
                "target",
                "temp_self_copy_exception_version",
            ],
            "copy_until_end_of_turn.temp_self_copy_exception",
        )?;
        let version = exact_u16(
            &map["temp_self_copy_exception_version"],
            "temp_self_copy_exception_version",
        )?;
        if version != 1 {
            return Err(LoweringError::native(format!(
                "temp_self_copy_exception_version must be 1, got {version}"
            )));
        }
        CopyUntilEotVariant::TempSelfCopyException {
            version,
            source: exact_nonempty_str(&map["source"], "copy_until_end_of_turn.source")?.to_string(),
            target: exact_nonempty_str(&map["target"], "copy_until_end_of_turn.target")?.to_string(),
            copy_exception: map["copy_exception"].clone(),
        }
    } else if map.contains_key("controlled_artifact_copy_version") {
        has_exact_keys(
            &val,
            &["controlled_artifact_copy_version", "model", "op", "recipient"],
            "copy_until_end_of_turn.controlled_artifact_copy",
        )?;
        let version = exact_u16(
            &map["controlled_artifact_copy_version"],
            "controlled_artifact_copy_version",
        )?;
        if !matches!(version, 1 | 2) {
            return Err(LoweringError::native(format!(
                "controlled_artifact_copy_version must be 1 or 2, got {version}"
            )));
        }
        CopyUntilEotVariant::ControlledArtifactCopy {
            version,
            model: exact_nonempty_str(&map["model"], "copy_until_end_of_turn.model")?.to_string(),
            recipient: exact_nonempty_str(&map["recipient"], "copy_until_end_of_turn.recipient")?
                .to_string(),
        }
    } else if map.contains_key("linked_entry_vehicle_copy") {
        has_exact_keys(
            &val,
            &["linked_entry_vehicle_copy", "op", "source"],
            "copy_until_end_of_turn.linked_entry_vehicle_copy",
        )?;
        let version = exact_u16(&map["linked_entry_vehicle_copy"], "linked_entry_vehicle_copy")?;
        if version != 1 {
            return Err(LoweringError::native(format!(
                "linked_entry_vehicle_copy must be 1, got {version}"
            )));
        }
        CopyUntilEotVariant::LinkedEntryVehicleCopy {
            version,
            source: exact_nonempty_str(&map["source"], "copy_until_end_of_turn.source")?.to_string(),
        }
    } else if map.contains_key("graveyard_exile_copy_version") {
        has_exact_keys(
            &val,
            &["graveyard_exile_copy_version", "op", "source", "target"],
            "copy_until_end_of_turn.graveyard_exile_copy",
        )?;
        let version = exact_u16(&map["graveyard_exile_copy_version"], "graveyard_exile_copy_version")?;
        if version != 1 {
            return Err(LoweringError::native(format!(
                "graveyard_exile_copy_version must be 1, got {version}"
            )));
        }
        CopyUntilEotVariant::GraveyardExileCopy {
            version,
            source: exact_nonempty_str(&map["source"], "copy_until_end_of_turn.source")?.to_string(),
            target: exact_nonempty_str(&map["target"], "copy_until_end_of_turn.target")?.to_string(),
        }
    } else if map.contains_key("first_main_named_copy_version") {
        has_exact_keys(
            &val,
            &["first_main_named_copy_version", "name", "op", "source", "target"],
            "copy_until_end_of_turn.first_main_named_copy",
        )?;
        let version = exact_u16(
            &map["first_main_named_copy_version"],
            "first_main_named_copy_version",
        )?;
        if version != 1 {
            return Err(LoweringError::native(format!(
                "first_main_named_copy_version must be 1, got {version}"
            )));
        }
        CopyUntilEotVariant::FirstMainNamedCopy {
            version,
            name: exact_nonempty_str(&map["name"], "copy_until_end_of_turn.name")?.to_string(),
            source: exact_nonempty_str(&map["source"], "copy_until_end_of_turn.source")?.to_string(),
            target: exact_nonempty_str(&map["target"], "copy_until_end_of_turn.target")?.to_string(),
        }
    } else if map.contains_key("land_self_copy_version") {
        has_exact_keys(
            &val,
            &["land_self_copy_version", "op", "source", "target"],
            "copy_until_end_of_turn.land_self_copy",
        )?;
        let version = exact_u16(&map["land_self_copy_version"], "land_self_copy_version")?;
        if version != 1 {
            return Err(LoweringError::native(format!(
                "land_self_copy_version must be 1, got {version}"
            )));
        }
        CopyUntilEotVariant::LandSelfCopy {
            version,
            source: exact_nonempty_str(&map["source"], "copy_until_end_of_turn.source")?.to_string(),
            target: exact_nonempty_str(&map["target"], "copy_until_end_of_turn.target")?.to_string(),
        }
    } else if map.contains_key("persistent_public_copy_version") {
        has_exact_keys(
            &val,
            &["model", "op", "persistent_public_copy_version", "recipient"],
            "copy_until_end_of_turn.persistent_public_copy",
        )?;
        let version = exact_u16(
            &map["persistent_public_copy_version"],
            "persistent_public_copy_version",
        )?;
        if version != 1 {
            return Err(LoweringError::native(format!(
                "persistent_public_copy_version must be 1, got {version}"
            )));
        }
        CopyUntilEotVariant::PersistentPublicCopy {
            version,
            model: exact_nonempty_str(&map["model"], "copy_until_end_of_turn.model")?.to_string(),
            recipient: exact_nonempty_str(&map["recipient"], "copy_until_end_of_turn.recipient")?
                .to_string(),
        }
    } else if map.contains_key("persistent_self_copy_trigger_version") {
        let with_name = map.contains_key("name");
        let keys: &[&str] = if with_name {
            &[
                "name",
                "op",
                "persistent_self_copy_trigger_version",
                "source",
                "target",
            ]
        } else {
            &[
                "op",
                "persistent_self_copy_trigger_version",
                "source",
                "target",
            ]
        };
        has_exact_keys(
            &val,
            keys,
            "copy_until_end_of_turn.persistent_self_copy_trigger",
        )?;
        let version = exact_u16(
            &map["persistent_self_copy_trigger_version"],
            "persistent_self_copy_trigger_version",
        )?;
        if !matches!(version, 1 | 2) {
            return Err(LoweringError::native(format!(
                "persistent_self_copy_trigger_version must be 1 or 2, got {version}"
            )));
        }
        let name = if let Some(n) = map.get("name") {
            Some(exact_nonempty_str(n, "copy_until_end_of_turn.name")?.to_string())
        } else {
            None
        };
        CopyUntilEotVariant::PersistentSelfCopyTrigger {
            version,
            name,
            source: exact_nonempty_str(&map["source"], "copy_until_end_of_turn.source")?.to_string(),
            target: exact_nonempty_str(&map["target"], "copy_until_end_of_turn.target")?.to_string(),
        }
    } else if map.contains_key("retained_color_upkeep_copy_version") {
        let version = exact_u16(
            &map["retained_color_upkeep_copy_version"],
            "retained_color_upkeep_copy_version",
        )?;
        if version != 1 {
            return Err(LoweringError::native(format!(
                "retained_color_upkeep_copy_version must be 1, got {version}"
            )));
        }
        CopyUntilEotVariant::RetainedColorUpkeepCopy {
            version,
            raw: val,
        }
    } else {
        return Err(LoweringError::native(
            "copy_until_end_of_turn is missing a recognized version discriminator",
        ));
    };

    Ok(CopyUntilEndOfTurnV6Spec { variant })
}

// ---------------------------------------------------------------------------
// 4. put_card_from_hand
// ---------------------------------------------------------------------------

/// Typed query filter for `put_card_from_hand` (covers 16-key base and 22-key extended shapes).
#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct HandCardQuerySpec {
    pub colors_all: Vec<String>,
    pub colors_any: Vec<String>,
    pub controller: Option<String>,
    pub exclude_ref: Option<String>,
    pub excluded_types: Vec<String>,
    pub include_phased_out: bool,
    pub keywords_all: Vec<String>,
    pub known_to_actor: Option<String>,
    pub owner: Option<String>,
    pub subtypes_all: Vec<String>,
    pub supertypes_all: Vec<String>,
    pub tapped: Option<bool>,
    pub token: Option<bool>,
    pub types_all: Vec<String>,
    pub types_any: Vec<String>,
    pub zones: Vec<String>,
    pub colorless: Option<bool>,
    pub excluded_controllers: Vec<String>,
    pub excluded_subtypes: Vec<String>,
    pub minimum_color_count: Option<u16>,
    pub state_predicate: Option<Value>,
    pub subtypes_any: Vec<String>,
}

/// Strict typed spec for `op: "put_card_from_hand"`.
#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PutCardFromHandV6Spec {
    pub player: String,
    pub tapped: bool,
    pub query: HandCardQuerySpec,
}

pub fn is_put_card_from_hand_v6(map: &Map<String, Value>) -> bool {
    map.get("op").and_then(Value::as_str) == Some("put_card_from_hand")
        && has_key_set(map, PUT_CARD_FROM_HAND_KEYS)
}

pub fn parse_put_card_from_hand_v6(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
) -> LoweringResult<PutCardFromHandV6Spec> {
    require_v6(ctx, "put_card_from_hand")?;
    require_op(map, "put_card_from_hand")?;
    let val = Value::Object(map.clone());
    has_exact_keys(&val, PUT_CARD_FROM_HAND_KEYS, "put_card_from_hand")?;

    let player = exact_nonempty_str(&map["player"], "put_card_from_hand.player")?.to_string();
    if player != "$controller" {
        return Err(LoweringError::native(format!(
            "put_card_from_hand.player must be \"$controller\", got {player:?}"
        )));
    }
    let tapped = exact_bool(&map["tapped"], "put_card_from_hand.tapped")?;
    let q_obj = map["query"]
        .as_object()
        .ok_or_else(|| LoweringError::native("put_card_from_hand.query must be an object"))?;
    let extended = if has_key_set(q_obj, HAND_QUERY_BASE_KEYS) {
        false
    } else if has_key_set(q_obj, HAND_QUERY_EXTENDED_KEYS) {
        true
    } else {
        return Err(LoweringError::native(
            "put_card_from_hand.query does not match base (16-key) or extended (22-key) schema",
        ));
    };

    let parse_opt_bool = |key: &str| -> LoweringResult<Option<bool>> {
        match q_obj.get(key) {
            None | Some(Value::Null) => Ok(None),
            Some(v) => Ok(Some(exact_bool(v, &format!("put_card_from_hand.query.{key}"))?)),
        }
    };

    let query = HandCardQuerySpec {
        colors_all: parse_string_vec(&q_obj["colors_all"], "put_card_from_hand.query.colors_all")?,
        colors_any: parse_string_vec(&q_obj["colors_any"], "put_card_from_hand.query.colors_any")?,
        controller: parse_optional_str(&q_obj["controller"], "put_card_from_hand.query.controller")?,
        exclude_ref: parse_optional_str(&q_obj["exclude_ref"], "put_card_from_hand.query.exclude_ref")?,
        excluded_types: parse_string_vec(&q_obj["excluded_types"], "put_card_from_hand.query.excluded_types")?,
        include_phased_out: exact_bool(
            &q_obj["include_phased_out"],
            "put_card_from_hand.query.include_phased_out",
        )?,
        keywords_all: parse_string_vec(&q_obj["keywords_all"], "put_card_from_hand.query.keywords_all")?,
        known_to_actor: parse_optional_str(
            &q_obj["known_to_actor"],
            "put_card_from_hand.query.known_to_actor",
        )?,
        owner: parse_optional_str(&q_obj["owner"], "put_card_from_hand.query.owner")?,
        subtypes_all: parse_string_vec(&q_obj["subtypes_all"], "put_card_from_hand.query.subtypes_all")?,
        supertypes_all: parse_string_vec(&q_obj["supertypes_all"], "put_card_from_hand.query.supertypes_all")?,
        tapped: parse_opt_bool("tapped")?,
        token: parse_opt_bool("token")?,
        types_all: parse_string_vec(&q_obj["types_all"], "put_card_from_hand.query.types_all")?,
        types_any: parse_string_vec(&q_obj["types_any"], "put_card_from_hand.query.types_any")?,
        zones: parse_string_vec(&q_obj["zones"], "put_card_from_hand.query.zones")?,
        colorless: if extended { parse_opt_bool("colorless")? } else { None },
        excluded_controllers: if extended {
            parse_string_vec(
                &q_obj["excluded_controllers"],
                "put_card_from_hand.query.excluded_controllers",
            )?
        } else {
            Vec::new()
        },
        excluded_subtypes: if extended {
            parse_string_vec(
                &q_obj["excluded_subtypes"],
                "put_card_from_hand.query.excluded_subtypes",
            )?
        } else {
            Vec::new()
        },
        minimum_color_count: if extended && !q_obj["minimum_color_count"].is_null() {
            Some(exact_u16(
                &q_obj["minimum_color_count"],
                "put_card_from_hand.query.minimum_color_count",
            )?)
        } else {
            None
        },
        state_predicate: if extended && !q_obj["state_predicate"].is_null() {
            Some(q_obj["state_predicate"].clone())
        } else {
            None
        },
        subtypes_any: if extended {
            parse_string_vec(&q_obj["subtypes_any"], "put_card_from_hand.query.subtypes_any")?
        } else {
            Vec::new()
        },
    };

    if query.zones != ["hand"] {
        return Err(LoweringError::native(format!(
            "put_card_from_hand.query.zones must be [\"hand\"], got {:?}",
            query.zones
        )));
    }

    Ok(PutCardFromHandV6Spec {
        player,
        tapped,
        query,
    })
}

// ---------------------------------------------------------------------------
// 5. grant_cast_permission
// ---------------------------------------------------------------------------

/// Discriminated variant for Wave 8H `op: "grant_cast_permission"` shapes.
#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields, tag = "kind", rename_all = "snake_case")]
pub enum GrantCastPermissionV6Spec {
    TemporaryCastTiming {
        schema_version: u16,
        player: String,
        temporary_cast_timing: String,
        predicate: Option<String>,
    },
    ArtifactGraveyardCast {
        version: u16,
        card: String,
        owned_only: bool,
        source: String,
        types_any: Vec<String>,
        zone: String,
    },
    ControlledSubtypeDeathCast {
        schema_version: u16,
        binding_id: String,
        action: String,
        player: String,
    },
    OneOwnedGraveyardCreatureCast {
        version: u16,
        player: String,
    },
    LibraryTopLifePlayTurn {
        schema_version: u16,
        version: u16,
        player: String,
    },
    LoyaltyGraveyardCast {
        version: u16,
        card: String,
        player: String,
        source_sacrifice_graveyard_cast_version: u16,
        types_any: Vec<String>,
        zone: String,
    },
}

pub fn is_grant_cast_permission_v6(map: &Map<String, Value>) -> bool {
    map.get("op").and_then(Value::as_str) == Some("grant_cast_permission")
}

pub fn parse_grant_cast_permission_v6(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
) -> LoweringResult<GrantCastPermissionV6Spec> {
    require_v6(ctx, "grant_cast_permission")?;
    require_op(map, "grant_cast_permission")?;

    if has_key_set(map, GRANT_CAST_PERM_TIMING_KEYS)
        || has_key_set(map, GRANT_CAST_PERM_TIMING_PRED_KEYS)
    {
        let schema_version = exact_u16(
            &map["schema_version"],
            "grant_cast_permission.schema_version",
        )?;
        let predicate = if let Some(p) = map.get("predicate") {
            Some(exact_nonempty_str(p, "grant_cast_permission.predicate")?.to_string())
        } else {
            None
        };
        Ok(GrantCastPermissionV6Spec::TemporaryCastTiming {
            schema_version,
            player: exact_nonempty_str(&map["player"], "grant_cast_permission.player")?.to_string(),
            temporary_cast_timing: exact_nonempty_str(
                &map["temporary_cast_timing"],
                "grant_cast_permission.temporary_cast_timing",
            )?
            .to_string(),
            predicate,
        })
    } else if has_key_set(map, GRANT_CAST_PERM_ARTIFACT_GY_KEYS) {
        Ok(GrantCastPermissionV6Spec::ArtifactGraveyardCast {
            version: exact_u16(
                &map["artifact_graveyard_cast_version"],
                "grant_cast_permission.artifact_graveyard_cast_version",
            )?,
            card: exact_nonempty_str(&map["card"], "grant_cast_permission.card")?.to_string(),
            owned_only: exact_bool(&map["owned_only"], "grant_cast_permission.owned_only")?,
            source: exact_nonempty_str(&map["source"], "grant_cast_permission.source")?.to_string(),
            types_any: parse_string_vec(&map["types_any"], "grant_cast_permission.types_any")?,
            zone: exact_nonempty_str(&map["zone"], "grant_cast_permission.zone")?.to_string(),
        })
    } else if has_key_set(map, GRANT_CAST_PERM_SUBTYPE_DEATH_KEYS) {
        Ok(GrantCastPermissionV6Spec::ControlledSubtypeDeathCast {
            schema_version: exact_u16(
                &map["schema_version"],
                "grant_cast_permission.schema_version",
            )?,
            binding_id: exact_nonempty_str(
                &map["binding_id"],
                "grant_cast_permission.binding_id",
            )?
            .to_string(),
            action: exact_nonempty_str(
                &map["controlled_subtype_death_cast"],
                "grant_cast_permission.controlled_subtype_death_cast",
            )?
            .to_string(),
            player: exact_nonempty_str(&map["player"], "grant_cast_permission.player")?.to_string(),
        })
    } else if has_key_set(map, GRANT_CAST_PERM_ONE_OWNED_GY_CREATURE_KEYS) {
        Ok(GrantCastPermissionV6Spec::OneOwnedGraveyardCreatureCast {
            version: exact_u16(
                &map["one_owned_graveyard_creature_cast"],
                "grant_cast_permission.one_owned_graveyard_creature_cast",
            )?,
            player: exact_nonempty_str(&map["player"], "grant_cast_permission.player")?.to_string(),
        })
    } else if has_key_set(map, GRANT_CAST_PERM_LIB_TOP_LIFE_KEYS) {
        Ok(GrantCastPermissionV6Spec::LibraryTopLifePlayTurn {
            schema_version: exact_u16(
                &map["schema_version"],
                "grant_cast_permission.schema_version",
            )?,
            version: exact_u16(
                &map["library_top_life_play_turn"],
                "grant_cast_permission.library_top_life_play_turn",
            )?,
            player: exact_nonempty_str(&map["player"], "grant_cast_permission.player")?.to_string(),
        })
    } else if has_key_set(map, GRANT_CAST_PERM_LOYALTY_GY_KEYS) {
        Ok(GrantCastPermissionV6Spec::LoyaltyGraveyardCast {
            version: exact_u16(
                &map["loyalty_graveyard_cast"],
                "grant_cast_permission.loyalty_graveyard_cast",
            )?,
            card: exact_nonempty_str(&map["card"], "grant_cast_permission.card")?.to_string(),
            player: exact_nonempty_str(&map["player"], "grant_cast_permission.player")?.to_string(),
            source_sacrifice_graveyard_cast_version: exact_u16(
                &map["source_sacrifice_graveyard_cast_version"],
                "grant_cast_permission.source_sacrifice_graveyard_cast_version",
            )?,
            types_any: parse_string_vec(&map["types_any"], "grant_cast_permission.types_any")?,
            zone: exact_nonempty_str(&map["zone"], "grant_cast_permission.zone")?.to_string(),
        })
    } else {
        Err(LoweringError::native(
            "grant_cast_permission does not match any supported Wave 8H key set",
        ))
    }
}

// ---------------------------------------------------------------------------
// 6. offer_draw
// ---------------------------------------------------------------------------

/// Player reference accepted by `offer_draw` (`"$..."` binding or structured info object).
#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields, tag = "kind", rename_all = "snake_case")]
pub enum OfferDrawPlayerRef {
    Binding { value: String },
    DamageDealerControllerInformation { schema_version: u16 },
}

fn parse_offer_draw_player_ref(value: &Value, label: &str) -> LoweringResult<OfferDrawPlayerRef> {
    if let Some(s) = value.as_str() {
        if s.trim().is_empty() {
            return Err(LoweringError::native(format!(
                "{label} must be a non-empty string"
            )));
        }
        return Ok(OfferDrawPlayerRef::Binding {
            value: s.to_string(),
        });
    }
    let obj = has_exact_keys(value, DAMAGE_DEALER_INFO_KEYS, label)?;
    let kind = exact_nonempty_str(&obj["kind"], &format!("{label}.kind"))?;
    if kind != "damage_dealer_controller_information" {
        return Err(LoweringError::native(format!(
            "{label}.kind must be \"damage_dealer_controller_information\", got {kind:?}"
        )));
    }
    let schema_version = exact_u16(&obj["schema_version"], &format!("{label}.schema_version"))?;
    if schema_version != 1 {
        return Err(LoweringError::native(format!(
            "{label}.schema_version must be 1, got {schema_version}"
        )));
    }
    Ok(OfferDrawPlayerRef::DamageDealerControllerInformation { schema_version })
}

/// Discriminated variant for Wave 8H `op: "offer_draw"` shapes.
#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields, tag = "kind", rename_all = "snake_case")]
pub enum OfferDrawV6Spec {
    Base {
        count: u32,
        drawer: OfferDrawPlayerRef,
        player: OfferDrawPlayerRef,
        private: bool,
    },
    EventOptionalDraw {
        version: u16,
        count: u32,
        drawer: OfferDrawPlayerRef,
        player: OfferDrawPlayerRef,
        private: bool,
    },
    TemptDrawToken {
        version: u16,
        beneficiary: String,
        token: Value,
    },
    CastParticipant {
        version: u16,
        cast_participant: String,
        count: u32,
        private: bool,
        token: Option<Value>,
    },
    LifeReward {
        version: u16,
        count: u32,
        life_reward: u32,
        private: bool,
        reward_controller: String,
    },
    ProtectedPlayer {
        version: u16,
        count: u32,
        private: bool,
        protected_player: String,
    },
}

pub fn is_offer_draw_v6(map: &Map<String, Value>) -> bool {
    map.get("op").and_then(Value::as_str) == Some("offer_draw")
}

pub fn parse_offer_draw_v6(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
) -> LoweringResult<OfferDrawV6Spec> {
    require_v6(ctx, "offer_draw")?;
    require_op(map, "offer_draw")?;

    if has_key_set(map, OFFER_DRAW_BASE_KEYS) {
        Ok(OfferDrawV6Spec::Base {
            count: exact_u32(&map["count"], "offer_draw.count")?,
            drawer: parse_offer_draw_player_ref(&map["drawer"], "offer_draw.drawer")?,
            player: parse_offer_draw_player_ref(&map["player"], "offer_draw.player")?,
            private: exact_bool(&map["private"], "offer_draw.private")?,
        })
    } else if has_key_set(map, OFFER_DRAW_EVENT_KEYS) {
        let version = exact_u16(
            &map["event_optional_draw_version"],
            "offer_draw.event_optional_draw_version",
        )?;
        Ok(OfferDrawV6Spec::EventOptionalDraw {
            version,
            count: exact_u32(&map["count"], "offer_draw.count")?,
            drawer: parse_offer_draw_player_ref(&map["drawer"], "offer_draw.drawer")?,
            player: parse_offer_draw_player_ref(&map["player"], "offer_draw.player")?,
            private: exact_bool(&map["private"], "offer_draw.private")?,
        })
    } else if has_key_set(map, OFFER_DRAW_TEMPT_KEYS) {
        let version = exact_u16(
            &map["tempt_draw_token_version"],
            "offer_draw.tempt_draw_token_version",
        )?;
        if !matches!(version, 2 | 3) {
            return Err(LoweringError::native(format!(
                "offer_draw.tempt_draw_token_version must be 2 or 3, got {version}"
            )));
        }
        Ok(OfferDrawV6Spec::TemptDrawToken {
            version,
            beneficiary: exact_nonempty_str(&map["beneficiary"], "offer_draw.beneficiary")?
                .to_string(),
            token: map["token"].clone(),
        })
    } else if has_key_set(map, OFFER_DRAW_CAST_PARTICIPANT_KEYS)
        || has_key_set(map, OFFER_DRAW_CAST_PARTICIPANT_TOKEN_KEYS)
    {
        Ok(OfferDrawV6Spec::CastParticipant {
            version: exact_u16(
                &map["event_optional_draw_version"],
                "offer_draw.event_optional_draw_version",
            )?,
            cast_participant: exact_nonempty_str(
                &map["cast_participant"],
                "offer_draw.cast_participant",
            )?
            .to_string(),
            count: exact_u32(&map["count"], "offer_draw.count")?,
            private: exact_bool(&map["private"], "offer_draw.private")?,
            token: map.get("token").cloned(),
        })
    } else if has_key_set(map, OFFER_DRAW_LIFE_REWARD_KEYS) {
        Ok(OfferDrawV6Spec::LifeReward {
            version: exact_u16(
                &map["event_optional_draw_version"],
                "offer_draw.event_optional_draw_version",
            )?,
            count: exact_u32(&map["count"], "offer_draw.count")?,
            life_reward: exact_u32(&map["life_reward"], "offer_draw.life_reward")?,
            private: exact_bool(&map["private"], "offer_draw.private")?,
            reward_controller: exact_nonempty_str(
                &map["reward_controller"],
                "offer_draw.reward_controller",
            )?
            .to_string(),
        })
    } else if has_key_set(map, OFFER_DRAW_PROTECTED_PLAYER_KEYS) {
        Ok(OfferDrawV6Spec::ProtectedPlayer {
            version: exact_u16(
                &map["event_optional_draw_version"],
                "offer_draw.event_optional_draw_version",
            )?,
            count: exact_u32(&map["count"], "offer_draw.count")?,
            private: exact_bool(&map["private"], "offer_draw.private")?,
            protected_player: exact_nonempty_str(
                &map["protected_player"],
                "offer_draw.protected_player",
            )?
            .to_string(),
        })
    } else {
        Err(LoweringError::native(
            "offer_draw does not match any supported Wave 8H key set",
        ))
    }
}

// ---------------------------------------------------------------------------
// 7. move_public_zone_set
// ---------------------------------------------------------------------------

/// Typed `set` payload for `op: "move_public_zone_set"`.
#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PublicZoneMoveSetSpec {
    pub schema_version: u16,
    pub origin: String,
    pub destination: String,
    pub exclude_source: bool,
    pub relation_axis: Option<String>,
    pub seat_relation: Option<String>,
    pub target_seat: Option<String>,
    pub same_name_target: Option<String>,
    pub target_seats: Option<Value>,
    pub query: Value,
}

/// Optional `followup` payload for `op: "move_public_zone_set"`.
#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct MovePublicZoneFollowupSpec {
    pub schema_version: u16,
    pub query: Value,
    pub effect: Value,
}

/// Strict typed spec for `op: "move_public_zone_set"`.
#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct MovePublicZoneSetV6Spec {
    pub source: String,
    pub set: PublicZoneMoveSetSpec,
    pub followup: Option<MovePublicZoneFollowupSpec>,
}

pub fn is_move_public_zone_set_v6(map: &Map<String, Value>) -> bool {
    map.get("op").and_then(Value::as_str) == Some("move_public_zone_set")
        && (has_key_set(map, MOVE_PUBLIC_ZONE_SET_BASE_KEYS)
            || has_key_set(map, MOVE_PUBLIC_ZONE_SET_FOLLOWUP_KEYS))
}

pub fn parse_move_public_zone_set_v6(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
) -> LoweringResult<MovePublicZoneSetV6Spec> {
    require_v6(ctx, "move_public_zone_set")?;
    require_op(map, "move_public_zone_set")?;
    if !(has_key_set(map, MOVE_PUBLIC_ZONE_SET_BASE_KEYS)
        || has_key_set(map, MOVE_PUBLIC_ZONE_SET_FOLLOWUP_KEYS))
    {
        return Err(LoweringError::native(
            "move_public_zone_set must have exact keys [op, set, source] or [followup, op, set, source]",
        ));
    }

    let source = exact_nonempty_str(&map["source"], "move_public_zone_set.source")?.to_string();
    if source != "$source" {
        return Err(LoweringError::native(format!(
            "move_public_zone_set.source must be \"$source\", got {source:?}"
        )));
    }

    let set_obj = map["set"]
        .as_object()
        .ok_or_else(|| LoweringError::native("move_public_zone_set.set must be an object"))?;
    if !(has_key_set(set_obj, MOVE_SET_BASE_KEYS)
        || has_key_set(set_obj, MOVE_SET_SAME_NAME_KEYS)
        || has_key_set(set_obj, MOVE_SET_TARGET_SEATS_KEYS))
    {
        return Err(LoweringError::native(
            "move_public_zone_set.set does not match an admitted Wave 8H key set",
        ));
    }

    let set = PublicZoneMoveSetSpec {
        schema_version: exact_u16(
            &set_obj["schema_version"],
            "move_public_zone_set.set.schema_version",
        )?,
        origin: exact_nonempty_str(&set_obj["origin"], "move_public_zone_set.set.origin")?
            .to_string(),
        destination: exact_nonempty_str(
            &set_obj["destination"],
            "move_public_zone_set.set.destination",
        )?
        .to_string(),
        exclude_source: exact_bool(
            &set_obj["exclude_source"],
            "move_public_zone_set.set.exclude_source",
        )?,
        relation_axis: parse_optional_str(
            &set_obj["relation_axis"],
            "move_public_zone_set.set.relation_axis",
        )?,
        seat_relation: parse_optional_str(
            &set_obj["seat_relation"],
            "move_public_zone_set.set.seat_relation",
        )?,
        target_seat: parse_optional_str(
            &set_obj["target_seat"],
            "move_public_zone_set.set.target_seat",
        )?,
        same_name_target: set_obj
            .get("same_name_target")
            .map(|v| parse_optional_str(v, "move_public_zone_set.set.same_name_target"))
            .transpose()?
            .flatten(),
        target_seats: set_obj.get("target_seats").cloned(),
        query: set_obj["query"].clone(),
    };

    let followup = if let Some(fu_val) = map.get("followup") {
        let fu_obj = has_exact_keys(fu_val, MOVE_FOLLOWUP_KEYS, "move_public_zone_set.followup")?;
        Some(MovePublicZoneFollowupSpec {
            schema_version: exact_u16(
                &fu_obj["schema_version"],
                "move_public_zone_set.followup.schema_version",
            )?,
            query: fu_obj["query"].clone(),
            effect: fu_obj["effect"].clone(),
        })
    } else {
        None
    };

    Ok(MovePublicZoneSetV6Spec {
        source,
        set,
        followup,
    })
}

// ---------------------------------------------------------------------------
// 8. delayed_trigger `next_cast_copy`
// ---------------------------------------------------------------------------

/// `copies` count for `delayed_trigger.next_cast_copy`.
#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields, tag = "kind", rename_all = "snake_case")]
pub enum NextCastCopyCount {
    Fixed { value: u32 },
    ControllerCommanderCastCount,
}

/// Spell scope for `delayed_trigger.next_cast_copy`.
#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields, rename_all = "snake_case")]
pub enum NextCastCopyScope {
    InstantOrSorcery,
    Any,
    Lesson,
}

/// Strict typed spec for `op: "delayed_trigger"` with `next_cast_copy`.
#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct NextCastCopyV6Spec {
    pub controller: String,
    pub schema_version: u16,
    pub copies: NextCastCopyCount,
    pub maximum_mana_value: Option<u32>,
    pub scope: NextCastCopyScope,
}

pub fn is_next_cast_copy_v6(map: &Map<String, Value>) -> bool {
    map.get("op").and_then(Value::as_str) == Some("delayed_trigger")
        && map.contains_key("next_cast_copy")
}

pub fn parse_next_cast_copy_v6(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
) -> LoweringResult<NextCastCopyV6Spec> {
    require_v6(ctx, "delayed_trigger.next_cast_copy")?;
    require_op(map, "delayed_trigger")?;
    let val = Value::Object(map.clone());
    has_exact_keys(&val, DELAYED_TRIGGER_NCC_KEYS, "delayed_trigger.next_cast_copy")?;

    let controller =
        exact_nonempty_str(&map["controller"], "delayed_trigger.controller")?.to_string();
    if controller != "$controller" {
        return Err(LoweringError::native(format!(
            "delayed_trigger.controller must be \"$controller\", got {controller:?}"
        )));
    }

    let ncc = has_exact_keys(
        &map["next_cast_copy"],
        NEXT_CAST_COPY_KEYS,
        "delayed_trigger.next_cast_copy",
    )?;
    let schema_version = exact_u16(
        &ncc["schema_version"],
        "delayed_trigger.next_cast_copy.schema_version",
    )?;
    if !matches!(schema_version, 1 | 2) {
        return Err(LoweringError::native(format!(
            "delayed_trigger.next_cast_copy.schema_version must be 1 or 2, got {schema_version}"
        )));
    }

    let copies = if let Some(s) = ncc["copies"].as_str() {
        if s == "controller_commander_cast_count" {
            NextCastCopyCount::ControllerCommanderCastCount
        } else {
            return Err(LoweringError::native(format!(
                "unsupported next_cast_copy.copies symbolic value {s:?}"
            )));
        }
    } else {
        let count = exact_u32(&ncc["copies"], "delayed_trigger.next_cast_copy.copies")?;
        if count == 0 {
            return Err(LoweringError::native(
                "delayed_trigger.next_cast_copy.copies must be positive",
            ));
        }
        NextCastCopyCount::Fixed { value: count }
    };

    let maximum_mana_value = if ncc["maximum_mana_value"].is_null() {
        None
    } else {
        Some(exact_u32(
            &ncc["maximum_mana_value"],
            "delayed_trigger.next_cast_copy.maximum_mana_value",
        )?)
    };

    let scope = match exact_str(&ncc["scope"], "delayed_trigger.next_cast_copy.scope")? {
        "instant_or_sorcery" => NextCastCopyScope::InstantOrSorcery,
        "any" => NextCastCopyScope::Any,
        "lesson" => NextCastCopyScope::Lesson,
        other => {
            return Err(LoweringError::native(format!(
                "unsupported next_cast_copy.scope {other:?}"
            )));
        }
    };

    Ok(NextCastCopyV6Spec {
        controller,
        schema_version,
        copies,
        maximum_mana_value,
        scope,
    })
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::game::lowering::input::{CardProgram, CardRecord};
    use serde_json::json;

    fn test_ctx<'a>(record: &'a CardRecord, program: &'a CardProgram, sv: u16) -> LoweringContext<'a> {
        LoweringContext::new(record, program, sv)
    }

    fn dummy_pair() -> (CardRecord, CardProgram) {
        let record: CardRecord = serde_json::from_value(json!({
            "oracle_id": "00000000-0000-0000-0000-000000000000",
            "name": "Test Fixture",
            "layout": "normal",
            "mana_cost": "{1}",
            "type_line": "Instant",
            "oracle_text": "",
            "colors": [],
            "color_identity": [],
            "legalities": {}
        }))
        .expect("dummy record");
        let program: CardProgram = serde_json::from_value(json!({
            "schema_version": 6,
            "faces": []
        }))
        .expect("dummy program");
        (record, program)
    }

    #[test]
    fn parses_counter_unless_pay_and_remove_counters_v6() {
        let (rec, prog) = dummy_pair();
        let ctx = test_ctx(&rec, &prog, 6);

        let cup = json!({
            "op": "counter_unless_pay",
            "schema_version": 2,
            "player": "$target.current_controller.0",
            "stack": "$target.0",
            "cost": {"B": 0, "C": 0, "G": 0, "GENERIC": 1, "R": 0, "U": 0, "W": 0}
        });
        let cup_map = cup.as_object().expect("cup map");
        assert!(is_counter_unless_pay_v6(cup_map));
        let parsed_cup = parse_counter_unless_pay_v6(&ctx, cup_map).expect("valid cup");
        assert_eq!(parsed_cup.cost.generic, 1);

        let rc = json!({
            "op": "remove_counters",
            "amount": 1,
            "card": "$source.zone_object",
            "counter": "charge",
            "source": "$source",
            "first_main_charge_removal_mana_version": 1
        });
        let rc_map = rc.as_object().expect("rc map");
        assert!(is_remove_counters_v6(rc_map));
        let parsed_rc = parse_remove_counters_v6(&ctx, rc_map).expect("valid rc");
        assert_eq!(parsed_rc.variant, RemoveCountersVariant::FirstMainChargeRemovalManaV1);
    }

    #[test]
    fn parses_copy_until_end_of_turn_and_put_card_from_hand_v6() {
        let (rec, prog) = dummy_pair();
        let ctx = test_ctx(&rec, &prog, 6);

        let cot = json!({
            "op": "copy_until_end_of_turn",
            "scope": "other_controlled_creatures_nonlegendary",
            "target": "$target.0",
            "temporary_creature_copy_set_version": 1
        });
        let cot_map = cot.as_object().expect("cot map");
        assert!(is_copy_until_end_of_turn_v6(cot_map));
        let parsed_cot = parse_copy_until_end_of_turn_v6(&ctx, cot_map).expect("valid cot");
        assert!(matches!(
            parsed_cot.variant,
            CopyUntilEotVariant::TemporaryCreatureCopySet { version: 1, .. }
        ));

        let pcfh = json!({
            "op": "put_card_from_hand",
            "player": "$controller",
            "tapped": false,
            "query": {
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
                "zones": ["hand"]
            }
        });
        let pcfh_map = pcfh.as_object().expect("pcfh map");
        assert!(is_put_card_from_hand_v6(pcfh_map));
        let parsed_pcfh = parse_put_card_from_hand_v6(&ctx, pcfh_map).expect("valid pcfh");
        assert_eq!(parsed_pcfh.query.types_all, vec!["creature".to_string()]);
    }

    #[test]
    fn parses_grant_cast_permission_and_offer_draw_v6() {
        let (rec, prog) = dummy_pair();
        let ctx = test_ctx(&rec, &prog, 6);

        let gcp = json!({
            "op": "grant_cast_permission",
            "player": "$controller",
            "schema_version": 3,
            "predicate": "source_chosen_creature_type",
            "temporary_cast_timing": "next_chosen_type"
        });
        let gcp_map = gcp.as_object().expect("gcp map");
        assert!(is_grant_cast_permission_v6(gcp_map));
        let parsed_gcp = parse_grant_cast_permission_v6(&ctx, gcp_map).expect("valid gcp");
        assert!(matches!(
            parsed_gcp,
            GrantCastPermissionV6Spec::TemporaryCastTiming {
                schema_version: 3,
                ..
            }
        ));

        let od = json!({
            "op": "offer_draw",
            "count": 1,
            "event_optional_draw_version": 3,
            "drawer": {"kind": "damage_dealer_controller_information", "schema_version": 1},
            "player": {"kind": "damage_dealer_controller_information", "schema_version": 1},
            "private": true
        });
        let od_map = od.as_object().expect("od map");
        assert!(is_offer_draw_v6(od_map));
        let parsed_od = parse_offer_draw_v6(&ctx, od_map).expect("valid od");
        assert!(matches!(
            parsed_od,
            OfferDrawV6Spec::EventOptionalDraw { version: 3, .. }
        ));
    }

    #[test]
    fn parses_move_public_zone_set_and_next_cast_copy_v6() {
        let (rec, prog) = dummy_pair();
        let ctx = test_ctx(&rec, &prog, 6);

        let mpzs = json!({
            "op": "move_public_zone_set",
            "source": "$source",
            "set": {
                "schema_version": 1,
                "origin": "graveyard",
                "destination": "hand",
                "exclude_source": false,
                "relation_axis": null,
                "seat_relation": null,
                "target_seat": null,
                "query": {"zones": ["graveyard"]}
            },
            "followup": {
                "schema_version": 1,
                "query": {"zones": ["graveyard"]},
                "effect": {"op": "life", "amount": 1}
            }
        });
        let mpzs_map = mpzs.as_object().expect("mpzs map");
        assert!(is_move_public_zone_set_v6(mpzs_map));
        let parsed_mpzs = parse_move_public_zone_set_v6(&ctx, mpzs_map).expect("valid mpzs");
        assert!(parsed_mpzs.followup.is_some());

        let ncc = json!({
            "op": "delayed_trigger",
            "controller": "$controller",
            "next_cast_copy": {
                "copies": 1,
                "maximum_mana_value": 4,
                "schema_version": 1,
                "scope": "instant_or_sorcery"
            }
        });
        let ncc_map = ncc.as_object().expect("ncc map");
        assert!(is_next_cast_copy_v6(ncc_map));
        let parsed_ncc = parse_next_cast_copy_v6(&ctx, ncc_map).expect("valid ncc");
        assert_eq!(parsed_ncc.scope, NextCastCopyScope::InstantOrSorcery);
        assert_eq!(parsed_ncc.maximum_mana_value, Some(4));
    }

    #[test]
    fn rejects_pre_v6_and_unknown_fields() {
        let (rec, prog) = dummy_pair();
        let ctx_v5 = test_ctx(&rec, &prog, 5);
        let ctx_v6 = test_ctx(&rec, &prog, 6);

        let ncc = json!({
            "op": "delayed_trigger",
            "controller": "$controller",
            "next_cast_copy": {
                "copies": 1,
                "maximum_mana_value": null,
                "schema_version": 1,
                "scope": "any"
            }
        });
        assert!(parse_next_cast_copy_v6(&ctx_v5, ncc.as_object().expect("map")).is_err());

        let extra = json!({
            "op": "counter_unless_pay",
            "schema_version": 2,
            "player": "$target.current_controller.0",
            "stack": "$target.0",
            "cost": {"B": 0, "C": 0, "G": 0, "GENERIC": 1, "R": 0, "U": 0, "W": 0},
            "unexpected": true
        });
        assert!(parse_counter_unless_pay_v6(&ctx_v6, extra.as_object().expect("map")).is_err());
    }
}
