//! W8_HOOKLIST:
//! // Wave 8K (`w8_tail_clusters_b`) — additive zero-compile submodule covering
//! // the top 8 uncovered native error clusters in `np_project_v6_wave7_final/results.jsonl`
//! // ranks #341..#380 (excluding `lowered` and `blocked_upstream`), joined against
//! // `corpus_enriched_jsonl`:
//! //   1. #342 `grant_target_graveyard_flashback` (7 blocked_native cards, 7 corpus nodes)
//! //   2. #343 `exile_all` + `airbend_selected_permanents` (7 blocked_native cards, 8 corpus nodes)
//! //   3. #345 `tap` + `controlled_source_untap_restraint_version` (6 blocked_native cards, 7 corpus nodes)
//! //   4. #349 `remove_from_combat` (7 blocked_native cards, 7 corpus nodes)
//! //   5. #350 event `"card.discarded.opponent_effect.self"` (7 blocked_native cards)
//! //   6. #352 event `"ability.nonmana.activated"` (7 blocked_native cards)
//! //   7. #353 event `"player.surveilled"` (7 blocked_native cards)
//! //   8. #355 `put_cards_from_hand` (7 blocked_native cards, 8 corpus nodes including 1 blocked_upstream)
//! //
//! // 1. `lowering/mod.rs`:
//! //      mod w8_tail_clusters_b;
//! //
//! // 2. `lowering/instructions.rs`:
//! //      - Register `grant_target_graveyard_flashback` ->
//! //          `super::w8_tail_clusters_b::parse_grant_target_graveyard_flashback_spec`
//! //      - Register `remove_from_combat` ->
//! //          `super::w8_tail_clusters_b::parse_remove_from_combat_spec`
//! //      - Register `put_cards_from_hand` ->
//! //          `super::w8_tail_clusters_b::parse_put_cards_from_hand_spec`
//! //      - In `exile_all` lowering, detect `airbend_selected_permanents` and call
//! //          `super::w8_tail_clusters_b::parse_exile_all_airbend_spec`
//! //      - In `tap` lowering, detect `controlled_source_untap_restraint_version` and call
//! //          `super::w8_tail_clusters_b::parse_tap_untap_restraint_spec`
//! //
//! // 3. `lowering/triggers.rs` (or ability envelope dispatch):
//! //      - Route `"card.discarded.opponent_effect.self"` through
//! //          `super::w8_tail_clusters_b::parse_discarded_opponent_effect_self_event`
//! //      - Route `"ability.nonmana.activated"` through
//! //          `super::w8_tail_clusters_b::parse_nonmana_activated_event`
//! //      - Route `"player.surveilled"` through
//! //          `super::w8_tail_clusters_b::parse_player_surveilled_event`
//! //
//! // 4. Required runtime/artifact unlocks outside this standalone submodule:
//! //      - `grant_target_graveyard_flashback`: runtime operation granting flashback
//! //        until end of turn to a targeted instant/sorcery card in a graveyard.
//! //      - `airbend_selected_permanents`: runtime airbend exile-and-cast-permission
//! //        semantics on `exile_all` parameterized by positive `u16` schema id.
//! //      - `controlled_source_untap_restraint_version`: runtime untap-step restraint
//! //        tied to the source permanent remaining controlled/tapped (versions 1 and 2).
//! //      - `remove_from_combat`: runtime combat-removal operation supporting optional
//! //        pre-removal untap (`"before"`).
//! //      - `card.discarded.opponent_effect.self`: trigger timing in
//! //        `public_discard_destination` gated on opponent-effect discard source.
//! //      - `ability.nonmana.activated`: trigger timing in `battlefield` for non-mana
//! //        activated abilities with structured condition predicates.
//! //      - `player.surveilled`: trigger timing in `battlefield` and `graveyard` fired
//! //        when a player completes a surveil action.
//! //      - `put_cards_from_hand`: runtime hand-to-battlefield selection operation
//! //        carrying bounded/unbounded `maximum`, `tapped` entry flag, and `HandCardQuerySpec`.

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

use super::context::{
    exact_bool, exact_str, exact_str_list, exact_u16, exact_u64, has_exact_keys, LoweringContext,
    LoweringError, LoweringResult,
};

// ---------------------------------------------------------------------------
// Exact corpus IR key envelopes
// ---------------------------------------------------------------------------

const GRANT_GRAVEYARD_FLASHBACK_KEYS: &[&str] = &["op", "card", "schema_version"];

const EXILE_ALL_AIRBEND_KEYS: &[&str] = &["op", "cards", "airbend_selected_permanents"];

const TAP_UNTAP_RESTRAINT_KEYS: &[&str] = &[
    "op",
    "card",
    "controlled_source_untap_restraint_version",
];

const REMOVE_FROM_COMBAT_KEYS_MIN: &[&str] = &["op", "card"];
const REMOVE_FROM_COMBAT_KEYS_WITH_UNTAP: &[&str] = &["op", "card", "untap"];

const PUT_CARDS_FROM_HAND_KEYS: &[&str] = &["op", "player", "selection"];
const PUT_CARDS_SELECTION_KEYS: &[&str] = &["maximum", "query", "schema_version", "tapped"];
const HAND_QUERY_KEYS: &[&str] = &[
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

const EVENT_KEYS_ONLY: &[&str] = &["event"];
const EVENT_KEYS_WITH_EFFECTS: &[&str] = &["event", "effect_nodes"];
const EVENT_KEYS_WITH_CONDITION: &[&str] = &["event", "effect_nodes", "condition"];

// ---------------------------------------------------------------------------
// Schema version gating
// ---------------------------------------------------------------------------

pub const MIN_SCHEMA_VERSION: u16 = 6;

pub fn require_schema_v6(ctx: &LoweringContext<'_>, label: &str) -> LoweringResult<()> {
    if ctx.schema_version < MIN_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "{label} requires schema_version >= {MIN_SCHEMA_VERSION}, got {}",
            ctx.schema_version
        )));
    }
    Ok(())
}

fn check_exact_map_keys(
    map: &Map<String, Value>,
    expected: &[&str],
    label: &str,
) -> LoweringResult<()> {
    if map.len() != expected.len() {
        return Err(LoweringError::native(format!(
            "{label} expected {} exact keys {:?}, got {}",
            expected.len(),
            expected,
            map.len()
        )));
    }
    for key in expected {
        if !map.contains_key(*key) {
            return Err(LoweringError::native(format!(
                "{label} is missing required key {key:?}"
            )));
        }
    }
    for key in map.keys() {
        if !expected.contains(&key.as_str()) {
            return Err(LoweringError::native(format!(
                "{label} has unexpected key {key:?}"
            )));
        }
    }
    Ok(())
}

fn parse_optional_str(value: &Value, label: &str) -> LoweringResult<Option<String>> {
    if value.is_null() {
        Ok(None)
    } else {
        Ok(Some(exact_str(value, label)?.to_string()))
    }
}

fn parse_optional_bool(value: &Value, label: &str) -> LoweringResult<Option<bool>> {
    if value.is_null() {
        Ok(None)
    } else {
        Ok(Some(exact_bool(value, label)?))
    }
}

fn parse_optional_u16(value: &Value, label: &str) -> LoweringResult<Option<u16>> {
    if value.is_null() {
        Ok(None)
    } else {
        Ok(Some(exact_u16(value, label)?))
    }
}

fn parse_effect_nodes(value: &Value, label: &str) -> LoweringResult<Vec<u32>> {
    let arr = value
        .as_array()
        .ok_or_else(|| LoweringError::native(format!("{label} must be a JSON array")))?;
    let mut out = Vec::with_capacity(arr.len());
    for (idx, item) in arr.iter().enumerate() {
        let v = exact_u64(item, &format!("{label}[{idx}]"))?;
        let node_id = u32::try_from(v).map_err(|_| {
            LoweringError::native(format!("{label}[{idx}] exceeds u32 range: {v}"))
        })?;
        out.push(node_id);
    }
    Ok(out)
}

// ---------------------------------------------------------------------------
// 1. #342: `grant_target_graveyard_flashback`
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct GrantTargetGraveyardFlashbackSpec {
    pub op: String,
    pub card: String,
    pub schema_version: u16,
}

impl GrantTargetGraveyardFlashbackSpec {
    pub fn validate(&self) -> LoweringResult<()> {
        if self.op != "grant_target_graveyard_flashback" {
            return Err(LoweringError::native(format!(
                "grant_target_graveyard_flashback unexpected op {:?}",
                self.op
            )));
        }
        if self.card.is_empty() {
            return Err(LoweringError::native(
                "grant_target_graveyard_flashback `card` must be non-empty",
            ));
        }
        if self.schema_version != 1 {
            return Err(LoweringError::native(format!(
                "grant_target_graveyard_flashback unsupported schema_version {}",
                self.schema_version
            )));
        }
        Ok(())
    }
}

pub fn parse_grant_target_graveyard_flashback_spec(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
) -> LoweringResult<GrantTargetGraveyardFlashbackSpec> {
    const LABEL: &str = "grant_target_graveyard_flashback";
    require_schema_v6(ctx, LABEL)?;
    check_exact_map_keys(map, GRANT_GRAVEYARD_FLASHBACK_KEYS, LABEL)?;
    let spec = GrantTargetGraveyardFlashbackSpec {
        op: exact_str(&map["op"], "grant_target_graveyard_flashback.op")?.to_string(),
        card: exact_str(&map["card"], "grant_target_graveyard_flashback.card")?.to_string(),
        schema_version: exact_u16(
            &map["schema_version"],
            "grant_target_graveyard_flashback.schema_version",
        )?,
    };
    spec.validate()?;
    Ok(spec)
}

// ---------------------------------------------------------------------------
// 2. #343: `exile_all` + `airbend_selected_permanents`
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ExileAllAirbendSpec {
    pub op: String,
    pub cards: String,
    pub airbend_selected_permanents: u16,
}

impl ExileAllAirbendSpec {
    pub fn validate(&self) -> LoweringResult<()> {
        if self.op != "exile_all" {
            return Err(LoweringError::native(format!(
                "exile_all.airbend_selected_permanents unexpected op {:?}",
                self.op
            )));
        }
        if self.cards != "$targets" {
            return Err(LoweringError::native(format!(
                "exile_all.airbend_selected_permanents expected cards \"$targets\", got {:?}",
                self.cards
            )));
        }
        if self.airbend_selected_permanents == 0 {
            return Err(LoweringError::native(
                "exile_all.airbend_selected_permanents must be >= 1",
            ));
        }
        Ok(())
    }
}

pub fn parse_exile_all_airbend_spec(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
) -> LoweringResult<ExileAllAirbendSpec> {
    const LABEL: &str = "exile_all.airbend_selected_permanents";
    require_schema_v6(ctx, LABEL)?;
    check_exact_map_keys(map, EXILE_ALL_AIRBEND_KEYS, LABEL)?;
    let spec = ExileAllAirbendSpec {
        op: exact_str(&map["op"], "exile_all.op")?.to_string(),
        cards: exact_str(&map["cards"], "exile_all.cards")?.to_string(),
        airbend_selected_permanents: exact_u16(
            &map["airbend_selected_permanents"],
            "exile_all.airbend_selected_permanents",
        )?,
    };
    spec.validate()?;
    Ok(spec)
}

// ---------------------------------------------------------------------------
// 3. #345: `tap` + `controlled_source_untap_restraint_version`
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct TapUntapRestraintSpec {
    pub op: String,
    pub card: String,
    pub controlled_source_untap_restraint_version: u16,
}

impl TapUntapRestraintSpec {
    pub fn validate(&self) -> LoweringResult<()> {
        if self.op != "tap" {
            return Err(LoweringError::native(format!(
                "tap.controlled_source_untap_restraint_version unexpected op {:?}",
                self.op
            )));
        }
        if self.card.is_empty() {
            return Err(LoweringError::native(
                "tap.controlled_source_untap_restraint_version `card` must be non-empty",
            ));
        }
        if !matches!(self.controlled_source_untap_restraint_version, 1 | 2) {
            return Err(LoweringError::native(format!(
                "tap.controlled_source_untap_restraint_version unsupported version {}",
                self.controlled_source_untap_restraint_version
            )));
        }
        Ok(())
    }
}

pub fn parse_tap_untap_restraint_spec(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
) -> LoweringResult<TapUntapRestraintSpec> {
    const LABEL: &str = "tap.controlled_source_untap_restraint_version";
    require_schema_v6(ctx, LABEL)?;
    check_exact_map_keys(map, TAP_UNTAP_RESTRAINT_KEYS, LABEL)?;
    let spec = TapUntapRestraintSpec {
        op: exact_str(&map["op"], "tap.op")?.to_string(),
        card: exact_str(&map["card"], "tap.card")?.to_string(),
        controlled_source_untap_restraint_version: exact_u16(
            &map["controlled_source_untap_restraint_version"],
            "tap.controlled_source_untap_restraint_version",
        )?,
    };
    spec.validate()?;
    Ok(spec)
}

// ---------------------------------------------------------------------------
// 4. #349: `remove_from_combat`
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum RemoveFromCombatUntap {
    Before,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct RemoveFromCombatSpec {
    pub op: String,
    pub card: String,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub untap: Option<RemoveFromCombatUntap>,
}

impl RemoveFromCombatSpec {
    pub fn validate(&self) -> LoweringResult<()> {
        if self.op != "remove_from_combat" {
            return Err(LoweringError::native(format!(
                "remove_from_combat unexpected op {:?}",
                self.op
            )));
        }
        if self.card.is_empty() {
            return Err(LoweringError::native(
                "remove_from_combat `card` must be non-empty",
            ));
        }
        Ok(())
    }
}

pub fn parse_remove_from_combat_spec(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
) -> LoweringResult<RemoveFromCombatSpec> {
    const LABEL: &str = "remove_from_combat";
    require_schema_v6(ctx, LABEL)?;
    let untap = if map.contains_key("untap") {
        check_exact_map_keys(map, REMOVE_FROM_COMBAT_KEYS_WITH_UNTAP, LABEL)?;
        let raw_untap = exact_str(&map["untap"], "remove_from_combat.untap")?;
        if raw_untap != "before" {
            return Err(LoweringError::native(format!(
                "remove_from_combat unsupported `untap` value {raw_untap:?}"
            )));
        }
        Some(RemoveFromCombatUntap::Before)
    } else {
        check_exact_map_keys(map, REMOVE_FROM_COMBAT_KEYS_MIN, LABEL)?;
        None
    };
    let spec = RemoveFromCombatSpec {
        op: exact_str(&map["op"], "remove_from_combat.op")?.to_string(),
        card: exact_str(&map["card"], "remove_from_combat.card")?.to_string(),
        untap,
    };
    spec.validate()?;
    Ok(spec)
}

// ---------------------------------------------------------------------------
// 5-7. #350, #352, #353: Trigger event envelopes
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct TailTriggerEventSpec {
    pub event: String,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub effect_nodes: Vec<u32>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub condition: Option<Value>,
}

impl TailTriggerEventSpec {
    pub fn validate(&self, expected_event: &str) -> LoweringResult<()> {
        if self.event != expected_event {
            return Err(LoweringError::native(format!(
                "trigger event envelope expected {expected_event:?}, got {:?}",
                self.event
            )));
        }
        Ok(())
    }
}

fn parse_tail_trigger_event(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    expected_event: &str,
) -> LoweringResult<TailTriggerEventSpec> {
    require_schema_v6(ctx, expected_event)?;
    let (effect_nodes, condition) = if map.contains_key("condition") {
        check_exact_map_keys(map, EVENT_KEYS_WITH_CONDITION, expected_event)?;
        let nodes = parse_effect_nodes(
            &map["effect_nodes"],
            &format!("{expected_event}.effect_nodes"),
        )?;
        let cond = if map["condition"].is_null() {
            None
        } else {
            Some(map["condition"].clone())
        };
        (nodes, cond)
    } else if map.contains_key("effect_nodes") {
        check_exact_map_keys(map, EVENT_KEYS_WITH_EFFECTS, expected_event)?;
        let nodes = parse_effect_nodes(
            &map["effect_nodes"],
            &format!("{expected_event}.effect_nodes"),
        )?;
        (nodes, None)
    } else {
        check_exact_map_keys(map, EVENT_KEYS_ONLY, expected_event)?;
        (Vec::new(), None)
    };
    let spec = TailTriggerEventSpec {
        event: exact_str(&map["event"], &format!("{expected_event}.event"))?.to_string(),
        effect_nodes,
        condition,
    };
    spec.validate(expected_event)?;
    Ok(spec)
}

/// #350 `card.discarded.opponent_effect.self` (`active_zone = "public_discard_destination"`).
pub fn parse_discarded_opponent_effect_self_event(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
) -> LoweringResult<TailTriggerEventSpec> {
    parse_tail_trigger_event(ctx, map, "card.discarded.opponent_effect.self")
}

/// #352 `ability.nonmana.activated` (`active_zone = "battlefield"`).
pub fn parse_nonmana_activated_event(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
) -> LoweringResult<TailTriggerEventSpec> {
    parse_tail_trigger_event(ctx, map, "ability.nonmana.activated")
}

/// #353 `player.surveilled` (`active_zone = "battlefield"` or `"graveyard"`).
pub fn parse_player_surveilled_event(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
) -> LoweringResult<TailTriggerEventSpec> {
    parse_tail_trigger_event(ctx, map, "player.surveilled")
}

// ---------------------------------------------------------------------------
// 8. #355: `put_cards_from_hand`
// ---------------------------------------------------------------------------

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
    pub known_to_actor: Option<bool>,
    pub owner: Option<String>,
    pub subtypes_all: Vec<String>,
    pub supertypes_all: Vec<String>,
    pub tapped: Option<bool>,
    pub token: Option<bool>,
    pub types_all: Vec<String>,
    pub types_any: Vec<String>,
    pub zones: Vec<String>,
}

impl HandCardQuerySpec {
    pub fn validate(&self) -> LoweringResult<()> {
        if self.zones != ["hand"] {
            return Err(LoweringError::native(format!(
                "put_cards_from_hand.selection.query.zones must be [\"hand\"], got {:?}",
                self.zones
            )));
        }
        Ok(())
    }
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PutCardsSelectionSpec {
    pub maximum: Option<u16>,
    pub query: HandCardQuerySpec,
    pub schema_version: u16,
    pub tapped: bool,
}

impl PutCardsSelectionSpec {
    pub fn validate(&self) -> LoweringResult<()> {
        if let Some(max) = self.maximum {
            if max == 0 {
                return Err(LoweringError::native(
                    "put_cards_from_hand.selection.maximum must be >= 1 when present",
                ));
            }
        }
        if !matches!(self.schema_version, 1..=4) {
            return Err(LoweringError::native(format!(
                "put_cards_from_hand.selection unsupported schema_version {}",
                self.schema_version
            )));
        }
        self.query.validate()
    }
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PutCardsFromHandSpec {
    pub op: String,
    pub player: String,
    pub selection: PutCardsSelectionSpec,
}

impl PutCardsFromHandSpec {
    pub fn validate(&self) -> LoweringResult<()> {
        if self.op != "put_cards_from_hand" {
            return Err(LoweringError::native(format!(
                "put_cards_from_hand unexpected op {:?}",
                self.op
            )));
        }
        if self.player.is_empty() {
            return Err(LoweringError::native(
                "put_cards_from_hand `player` must be non-empty",
            ));
        }
        self.selection.validate()
    }
}

fn str_vec(value: &Value, label: &str) -> LoweringResult<Vec<String>> {
    Ok(exact_str_list(value, label)?
        .into_iter()
        .map(str::to_string)
        .collect())
}

pub fn parse_put_cards_from_hand_spec(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
) -> LoweringResult<PutCardsFromHandSpec> {
    const LABEL: &str = "put_cards_from_hand";
    require_schema_v6(ctx, LABEL)?;
    check_exact_map_keys(map, PUT_CARDS_FROM_HAND_KEYS, LABEL)?;

    let sel_map = has_exact_keys(
        &map["selection"],
        PUT_CARDS_SELECTION_KEYS,
        "put_cards_from_hand.selection",
    )?;
    let query_map = has_exact_keys(
        &sel_map["query"],
        HAND_QUERY_KEYS,
        "put_cards_from_hand.selection.query",
    )?;

    let query = HandCardQuerySpec {
        colors_all: str_vec(&query_map["colors_all"], "query.colors_all")?,
        colors_any: str_vec(&query_map["colors_any"], "query.colors_any")?,
        controller: parse_optional_str(&query_map["controller"], "query.controller")?,
        exclude_ref: parse_optional_str(&query_map["exclude_ref"], "query.exclude_ref")?,
        excluded_types: str_vec(&query_map["excluded_types"], "query.excluded_types")?,
        include_phased_out: exact_bool(
            &query_map["include_phased_out"],
            "query.include_phased_out",
        )?,
        keywords_all: str_vec(&query_map["keywords_all"], "query.keywords_all")?,
        known_to_actor: parse_optional_bool(&query_map["known_to_actor"], "query.known_to_actor")?,
        owner: parse_optional_str(&query_map["owner"], "query.owner")?,
        subtypes_all: str_vec(&query_map["subtypes_all"], "query.subtypes_all")?,
        supertypes_all: str_vec(&query_map["supertypes_all"], "query.supertypes_all")?,
        tapped: parse_optional_bool(&query_map["tapped"], "query.tapped")?,
        token: parse_optional_bool(&query_map["token"], "query.token")?,
        types_all: str_vec(&query_map["types_all"], "query.types_all")?,
        types_any: str_vec(&query_map["types_any"], "query.types_any")?,
        zones: str_vec(&query_map["zones"], "query.zones")?,
    };

    let selection = PutCardsSelectionSpec {
        maximum: parse_optional_u16(&sel_map["maximum"], "selection.maximum")?,
        query,
        schema_version: exact_u16(&sel_map["schema_version"], "selection.schema_version")?,
        tapped: exact_bool(&sel_map["tapped"], "selection.tapped")?,
    };

    let spec = PutCardsFromHandSpec {
        op: exact_str(&map["op"], "put_cards_from_hand.op")?.to_string(),
        player: exact_str(&map["player"], "put_cards_from_hand.player")?.to_string(),
        selection,
    };
    spec.validate()?;
    Ok(spec)
}

// ---------------------------------------------------------------------------
// Focused unit tests
// ---------------------------------------------------------------------------

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    #[test]
    fn grant_target_graveyard_flashback_strict_roundtrip() {
        let raw = json!({
            "card": "$target.0",
            "op": "grant_target_graveyard_flashback",
            "schema_version": 1
        });
        let spec: GrantTargetGraveyardFlashbackSpec = serde_json::from_value(raw.clone()).unwrap();
        assert!(spec.validate().is_ok());
        assert_eq!(serde_json::to_value(&spec).unwrap(), raw);

        let extra = json!({
            "card": "$target.0",
            "op": "grant_target_graveyard_flashback",
            "schema_version": 1,
            "extra": true
        });
        assert!(serde_json::from_value::<GrantTargetGraveyardFlashbackSpec>(extra).is_err());
    }

    #[test]
    fn exile_all_airbend_and_tap_untap_restraint_validate() {
        let airbend: ExileAllAirbendSpec = serde_json::from_value(json!({
            "airbend_selected_permanents": 5,
            "cards": "$targets",
            "op": "exile_all"
        }))
        .unwrap();
        assert!(airbend.validate().is_ok());

        let zero_airbend: ExileAllAirbendSpec = serde_json::from_value(json!({
            "airbend_selected_permanents": 0,
            "cards": "$targets",
            "op": "exile_all"
        }))
        .unwrap();
        assert!(zero_airbend.validate().is_err());

        let tap_v2: TapUntapRestraintSpec = serde_json::from_value(json!({
            "card": "$target.0",
            "controlled_source_untap_restraint_version": 2,
            "op": "tap"
        }))
        .unwrap();
        assert!(tap_v2.validate().is_ok());

        let tap_bad_v: TapUntapRestraintSpec = serde_json::from_value(json!({
            "card": "$target.0",
            "controlled_source_untap_restraint_version": 3,
            "op": "tap"
        }))
        .unwrap();
        assert!(tap_bad_v.validate().is_err());
    }

    #[test]
    fn remove_from_combat_variants_roundtrip() {
        let with_untap: RemoveFromCombatSpec = serde_json::from_value(json!({
            "card": "$event.permanent_object",
            "op": "remove_from_combat",
            "untap": "before"
        }))
        .unwrap();
        assert!(with_untap.validate().is_ok());
        assert_eq!(with_untap.untap, Some(RemoveFromCombatUntap::Before));

        let plain: RemoveFromCombatSpec = serde_json::from_value(json!({
            "card": "$target.0",
            "op": "remove_from_combat"
        }))
        .unwrap();
        assert!(plain.validate().is_ok());
        assert_eq!(plain.untap, None);
    }

    #[test]
    fn tail_trigger_events_validate_exact_event_names() {
        let ev: TailTriggerEventSpec = serde_json::from_value(json!({
            "event": "player.surveilled",
            "effect_nodes": [0],
            "condition": { "field": "player", "op": "eq", "value": "$source.controller" }
        }))
        .unwrap();
        assert!(ev.validate("player.surveilled").is_ok());
        assert!(ev.validate("ability.nonmana.activated").is_err());

        let bare: TailTriggerEventSpec = serde_json::from_value(json!({
            "event": "card.discarded.opponent_effect.self"
        }))
        .unwrap();
        assert!(bare.validate("card.discarded.opponent_effect.self").is_ok());
    }

    #[test]
    fn put_cards_from_hand_strict_roundtrip_and_zone_guard() {
        let raw = json!({
            "op": "put_cards_from_hand",
            "player": "$controller",
            "selection": {
                "maximum": 2,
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
                    "types_all": [],
                    "types_any": ["creature", "land"],
                    "zones": ["hand"]
                },
                "schema_version": 2,
                "tapped": false
            }
        });
        let spec: PutCardsFromHandSpec = serde_json::from_value(raw.clone()).unwrap();
        assert!(spec.validate().is_ok());
        assert_eq!(serde_json::to_value(&spec).unwrap(), raw);

        let mut bad = spec.clone();
        bad.selection.query.zones = vec!["graveyard".to_string()];
        assert!(bad.validate().is_err());
    }
}
