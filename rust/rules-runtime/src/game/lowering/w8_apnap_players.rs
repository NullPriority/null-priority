//! W8_HOOKLIST:
//! Additive Wave 8E submodule for remaining `choose_cards_apnap` player selector
//! shapes and dynamic count operands mined from `np_project_v6_wave7_final/results.jsonl`
//! and `corpus_enriched_jsonl` (91 unique oracle_ids / 93 ops; 90 commander-legal oracle_ids).
//!
//! 1. Module registration in `rust/rules-runtime/src/game/lowering/mod.rs`:
//!    ```ignore
//!    mod w8_apnap_players;
//!    ```
//!
//! 2. Hook site in `rust/rules-runtime/src/game/lowering/instructions.rs`:
//!    In `lower_choose_cards_apnap` (line ~4655), after `lower_choose_cards_apnap_base`,
//!    `w7_inst_modal_choice::lower_choose_cards_apnap_w7`, and
//!    `w7_inst_draw_hand::lower_choose_cards_apnap_target_info`:
//!    ```ignore
//!    super::w8_apnap_players::parse_w8_apnap_selection(ctx.schema_version, map, targets)
//!    ```
//!    (converts `W8ApnapSelectionSpec` into `Operation::ChooseCardsApnap` once runtime
//!    variants for context/group/maximizer recipients and dynamic counts are wired).
//!
//! 3. Existing `RecipientRef` reuse (`game/artifacts/recipient.rs`):
//!    - `["$controller"]` -> `RecipientRef::Controller` (direct reuse)
//!    - `[{"kind": "target_controller_information", "index": 0, "schema_version": 1}]`
//!      -> `RecipientRef::TargetController { slot: 0 }` (direct reuse; permanent or spell target)
//!    - `[{"kind": "target_owner_information", "index": 0, "schema_version": 1}]`
//!      -> `RecipientRef::TargetOwner { slot: 0 }` (direct reuse)
//!    - `["$target.current_controller.0"]` -> `RecipientRef::TargetController { slot: 0 }`
//!      with explicit `current_controller` resolution semantics (e.g. Dismal Failure)
//!
//! 4. New v6+ recipient/count extensions required for runtime wiring:
//!    - Context player selectors:
//!        * `$context.target` (37 ops; e.g. Chilling Apparition, Greater Harvester, Cabal Slaver)
//!        * `$context.defending_player` (24 ops; e.g. Kibo, Uktabi Prince, Artisan of Kozilek)
//!        * `$context.player` (12 ops; e.g. Sunken Hope, Ruthless Winnower, Mana Breach)
//!        * `$context.previous_controller` (3 ops; e.g. Burning Sands, Earthlink, Bereavement)
//!        * `$context.controller` (2 ops; e.g. Tainted Aether, Oppression)
//!    - Set/group player selectors:
//!        * `other_players` (5 ops; e.g. Grave Pact, Rampage of the Valkyries, Shattergang Brothers)
//!        * `$targets` (3 ops; e.g. Ral Zarek, Guest Lecturer, Cabal Conditioning, Tinybones Joins Up)
//!        * `$target_group.<group_id>.<slot>` (1 op; e.g. Eriette's Whisper: `$target_group.clause_0.0`)
//!    - Dynamic player descriptor:
//!        * `{"kind": "land_count_maximizers", "schema_version": 1}` (1 op; e.g. Tectonic Hellion)
//!    - Dynamic count operands on `choose_cards_apnap`:
//!        * `"$context.amount"` (2 ops; e.g. Dreamstealer, Needle Specter)
//!        * `{"kind": "public_query_effect_amount", "schema_version": 1, ..}` (1 op; e.g. Cabal Conditioning)
//!
//! 5. Zero-compile additive standalone submodule: zero edits to existing files,
//!    zero `todo!`/`unimplemented!`, zero card-name dispatch, strict
//!    `#[serde(deny_unknown_fields)]` on every typed spec, and explicit
//!    `schema_version >= 6` gating on every public parser entrypoint.

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

use super::context::{LoweringError, LoweringResult, exact_str, exact_u16};
use super::predicates::lower_object_predicate_ext;
use crate::game::artifacts::private_selection::{ApnapAction, ApnapSelection, ApnapZone};
use crate::game::artifacts::{ObjectPredicate, RecipientRef, TargetRequirement};

/// Minimum schema version required for all Wave 8E `choose_cards_apnap` extensions.
pub const MIN_W8_APNAP_SCHEMA_VERSION: u16 = 6;

const APNAP_ALLOWED_KEYS: &[&str] = &[
    "op",
    "actor",
    "players",
    "zone",
    "predicate",
    "count",
    "then",
    "hidden",
    "prompt",
    "target",
];

const PLAYER_INFO_EXACT_KEYS: &[&str] = &["index", "kind", "schema_version"];
const LAND_MAXIMIZERS_EXACT_KEYS: &[&str] = &["kind", "schema_version"];
const PUBLIC_QUERY_AMOUNT_EXACT_KEYS: &[&str] =
    &["coefficient", "kind", "quantity", "schema_version"];

const CONTEXT_TARGET_SENTINEL: &str = "$context.target";
const CONTEXT_DEFENDING_PLAYER_SENTINEL: &str = "$context.defending_player";
const CONTEXT_PLAYER_SENTINEL: &str = "$context.player";
const CONTEXT_PREVIOUS_CONTROLLER_SENTINEL: &str = "$context.previous_controller";
const CONTEXT_CONTROLLER_SENTINEL: &str = "$context.controller";
const CONTEXT_AMOUNT_SENTINEL: &str = "$context.amount";
const CONTROLLER_SENTINEL: &str = "$controller";
const OTHER_PLAYERS_SENTINEL: &str = "other_players";
const ALL_TARGETS_SENTINEL: &str = "$targets";

const TARGET_CONTROLLER_INFO_KIND: &str = "target_controller_information";
const TARGET_OWNER_INFO_KIND: &str = "target_owner_information";
const LAND_COUNT_MAXIMIZERS_KIND: &str = "land_count_maximizers";
const PUBLIC_QUERY_AMOUNT_KIND: &str = "public_query_effect_amount";

/// Strict typed player selector covering all remaining Wave 8E `choose_cards_apnap`
/// shapes mined from `corpus_enriched_jsonl`.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields, tag = "kind", rename_all = "snake_case")]
pub enum W8ApnapPlayerSelector {
    /// `["$context.target"]` (e.g. combat-damage / event target player).
    ContextTarget,
    /// `["$context.defending_player"]` (e.g. attack triggers like Kibo, Artisan of Kozilek).
    ContextDefendingPlayer,
    /// `["$context.player"]` (e.g. upkeep / cast event player like Sunken Hope, Ruthless Winnower).
    ContextPlayer,
    /// `["$context.previous_controller"]` (e.g. permanent-left-battlefield triggers like Burning Sands).
    ContextPreviousController,
    /// `["$context.controller"]` (e.g. ETB / cast event controller like Tainted Aether, Oppression).
    ContextController,
    /// `["$controller"]` (the ability/spell controller).
    Controller,
    /// `"other_players"` (each player other than the event's player / controller, e.g. Grave Pact).
    OtherPlayers,
    /// `"$targets"` (all announced target players).
    AnnouncedTargets,
    /// `["$target.current_controller.<slot>"]` (current controller of announced target, e.g. Dismal Failure).
    TargetCurrentController { slot: u8 },
    /// `["$target_group.<group_id>.<slot>"]` (indexed member of a named target group, e.g. Eriette's Whisper).
    TargetGroupMember { group_id: String, slot: u8 },
    /// `[{"kind": "target_controller_information", "index": <slot>, "schema_version": 1}]`.
    TargetControllerInfo { slot: u8 },
    /// `[{"kind": "target_owner_information", "index": <slot>, "schema_version": 1}]`.
    TargetOwnerInfo { slot: u8 },
    /// `{"kind": "land_count_maximizers", "schema_version": 1}` (e.g. Tectonic Hellion).
    LandCountMaximizers,
}

impl W8ApnapPlayerSelector {
    /// Returns the existing `RecipientRef` when this selector maps losslessly
    /// onto an already-implemented artifact variant.
    pub fn as_existing_recipient_ref(&self) -> Option<RecipientRef> {
        match self {
            Self::Controller => Some(RecipientRef::Controller),
            Self::TargetControllerInfo { slot } => Some(RecipientRef::TargetController { slot: *slot }),
            Self::TargetOwnerInfo { slot } => Some(RecipientRef::TargetOwner { slot: *slot }),
            Self::TargetCurrentController { slot } => {
                Some(RecipientRef::TargetController { slot: *slot })
            }
            Self::ContextTarget
            | Self::ContextDefendingPlayer
            | Self::ContextPlayer
            | Self::ContextPreviousController
            | Self::ContextController
            | Self::OtherPlayers
            | Self::AnnouncedTargets
            | Self::TargetGroupMember { .. }
            | Self::LandCountMaximizers => None,
        }
    }

    /// True if this selector references an announced target slot or target group.
    pub const fn requires_target_binding(&self) -> bool {
        matches!(
            self,
            Self::AnnouncedTargets
                | Self::TargetCurrentController { .. }
                | Self::TargetGroupMember { .. }
                | Self::TargetControllerInfo { .. }
                | Self::TargetOwnerInfo { .. }
        )
    }

    /// Validates internal structural invariants on the selector.
    pub fn validate(&self) -> LoweringResult<()> {
        match self {
            Self::TargetGroupMember { group_id, .. } => {
                if !is_valid_group_id(group_id) {
                    return Err(err(format!(
                        "w8 choose_cards_apnap invalid target group id `{group_id}`"
                    )));
                }
            }
            Self::ContextTarget
            | Self::ContextDefendingPlayer
            | Self::ContextPlayer
            | Self::ContextPreviousController
            | Self::ContextController
            | Self::Controller
            | Self::OtherPlayers
            | Self::AnnouncedTargets
            | Self::TargetCurrentController { .. }
            | Self::TargetControllerInfo { .. }
            | Self::TargetOwnerInfo { .. }
            | Self::LandCountMaximizers => {}
        }
        Ok(())
    }
}

/// Strict typed count operand for `choose_cards_apnap`.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields, tag = "kind", rename_all = "snake_case")]
pub enum W8ApnapCountSpec {
    /// Positive fixed integer count.
    Fixed { value: u16 },
    /// `"$context.amount"` sentinel (e.g. Dreamstealer, Needle Specter).
    ContextAmount,
    /// `{"kind": "public_query_effect_amount", "schema_version": 1, "coefficient": <i32>, "quantity": {...}}`
    /// (e.g. Cabal Conditioning).
    PublicQueryEffectAmount {
        schema_version: u16,
        coefficient: i32,
        quantity_json: Value,
    },
}

impl W8ApnapCountSpec {
    pub fn validate(&self) -> LoweringResult<()> {
        match self {
            Self::Fixed { value } => {
                if *value == 0 {
                    return Err(err("w8 choose_cards_apnap `count` must be a positive u16"));
                }
            }
            Self::ContextAmount => {}
            Self::PublicQueryEffectAmount {
                schema_version,
                coefficient,
                quantity_json,
            } => {
                if *schema_version != 1 {
                    return Err(err(
                        "w8 choose_cards_apnap `public_query_effect_amount` requires schema_version 1",
                    ));
                }
                if *coefficient <= 0 {
                    return Err(err(
                        "w8 choose_cards_apnap `public_query_effect_amount` coefficient must be positive",
                    ));
                }
                if !quantity_json.is_object() {
                    return Err(err(
                        "w8 choose_cards_apnap `public_query_effect_amount` quantity must be an object",
                    ));
                }
            }
        }
        Ok(())
    }
}

/// Strict validated Wave 8E representation of a `choose_cards_apnap` instruction.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct W8ApnapSelectionSpec {
    pub schema_version: u16,
    pub players: W8ApnapPlayerSelector,
    pub zone: ApnapZone,
    pub predicate: ObjectPredicate,
    pub count: W8ApnapCountSpec,
    #[serde(default, skip_serializing_if = "std::ops::Not::not")]
    pub hidden: bool,
    pub action: ApnapAction,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub target_ref: Option<String>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub prompt: Option<String>,
}

impl W8ApnapSelectionSpec {
    /// Validates schema-v6 gating and all cross-field `ApnapSelection` invariants.
    pub fn validate(&self) -> LoweringResult<()> {
        if self.schema_version < MIN_W8_APNAP_SCHEMA_VERSION {
            return Err(err(format!(
                "w8 choose_cards_apnap requires schema version {MIN_W8_APNAP_SCHEMA_VERSION}+"
            )));
        }
        self.players.validate()?;
        self.count.validate()?;

        if let Some(prompt) = &self.prompt {
            if prompt.trim().is_empty() {
                return Err(err("w8 choose_cards_apnap `prompt` must be a non-empty string"));
            }
        }

        if let Some(target_ref) = &self.target_ref {
            match &self.players {
                W8ApnapPlayerSelector::TargetGroupMember { group_id, slot } => {
                    let expected = format!("$target_group.{group_id}.{slot}");
                    if target_ref != &expected {
                        return Err(err(format!(
                            "w8 choose_cards_apnap `target` must match `{expected}`"
                        )));
                    }
                }
                W8ApnapPlayerSelector::TargetCurrentController { slot }
                | W8ApnapPlayerSelector::TargetControllerInfo { slot }
                | W8ApnapPlayerSelector::TargetOwnerInfo { slot } => {
                    let expected = format!("$target.{slot}");
                    if target_ref != &expected {
                        return Err(err(format!(
                            "w8 choose_cards_apnap `target` must match `{expected}`"
                        )));
                    }
                }
                _ => {
                    return Err(err(
                        "w8 choose_cards_apnap unexpected `target` for non-targeted player selector",
                    ));
                }
            }
        }

        if self.hidden && self.zone != ApnapZone::Hand {
            return Err(err(
                "w8 choose_cards_apnap hidden selection is restricted to hand zone",
            ));
        }

        match (self.zone, self.action) {
            (ApnapZone::Hand, ApnapAction::Discard)
            | (ApnapZone::Battlefield, ApnapAction::Sacrifice)
            | (_, ApnapAction::Exile) => {}
            (_, ApnapAction::Discard) => {
                return Err(err("w8 choose_cards_apnap discard requires the hand zone"));
            }
            (_, ApnapAction::Sacrifice) => {
                return Err(err(
                    "w8 choose_cards_apnap sacrifice requires the battlefield zone",
                ));
            }
            (ApnapZone::Hand, ApnapAction::ReturnToHand) => {
                return Err(err(
                    "w8 choose_cards_apnap return_to_hand cannot select from hand",
                ));
            }
            (_, ApnapAction::ReturnToHand) => {}
        }

        Ok(())
    }

    /// Converts into an existing `ApnapSelection` when both `players` and `count`
    /// map losslessly onto already-implemented runtime types.
    pub fn try_into_existing_apnap_selection(&self) -> Option<ApnapSelection> {
        let players = self.players.as_existing_recipient_ref()?;
        let count = match self.count {
            W8ApnapCountSpec::Fixed { value } => value,
            W8ApnapCountSpec::ContextAmount | W8ApnapCountSpec::PublicQueryEffectAmount { .. } => {
                return None;
            }
        };
        let selection = ApnapSelection {
            players,
            zone: self.zone,
            predicate: self.predicate.clone(),
            count,
            minimum: None,
            hidden: self.hidden,
            action: self.action,
        };
        selection.validate().ok()?;
        Some(selection)
    }
}

/// Strictly parses a `choose_cards_apnap` JSON instruction into `W8ApnapSelectionSpec`
/// with explicit `schema_version >= 6` gating.
pub fn parse_w8_apnap_selection(
    schema_version: u16,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
) -> LoweringResult<W8ApnapSelectionSpec> {
    if schema_version < MIN_W8_APNAP_SCHEMA_VERSION {
        return Err(err(format!(
            "w8 choose_cards_apnap requires schema version {MIN_W8_APNAP_SCHEMA_VERSION}+"
        )));
    }
    if map.get("op").and_then(Value::as_str) != Some("choose_cards_apnap") {
        return Err(err("expected opcode `choose_cards_apnap`"));
    }
    for key in map.keys() {
        if !APNAP_ALLOWED_KEYS.contains(&key.as_str()) {
            return Err(err(format!(
                "w8 choose_cards_apnap has unsupported field `{key}`"
            )));
        }
    }
    if let Some(actor) = map.get("actor") {
        if actor.as_str() != Some(CONTROLLER_SENTINEL) {
            return Err(err("w8 choose_cards_apnap requires `$controller` actor"));
        }
    }
    let prompt = match map.get("prompt") {
        None => None,
        Some(v) => {
            let s = exact_str(v, "w8 choose_cards_apnap `prompt`")?;
            if s.trim().is_empty() {
                return Err(err("w8 choose_cards_apnap `prompt` must be a non-empty string"));
            }
            Some(s.to_string())
        }
    };
    let zone = parse_zone(map.get("zone"))?;
    let action = parse_action(map.get("then"))?;
    let players = parse_w8_apnap_player_selector(
        schema_version,
        map.get("players")
            .ok_or_else(|| err("w8 choose_cards_apnap missing required field `players`"))?,
    )?;

    if !players.requires_target_binding() && !targets.is_empty() {
        return Err(err(
            "w8 choose_cards_apnap untargeted player selector does not accept targets",
        ));
    }
    if let W8ApnapPlayerSelector::AnnouncedTargets = players {
        if targets.is_empty() {
            return Err(err(
                "w8 choose_cards_apnap `$targets` requires at least one target",
            ));
        }
    }
    if matches!(
        players,
        W8ApnapPlayerSelector::TargetCurrentController { .. }
            | W8ApnapPlayerSelector::TargetControllerInfo { .. }
            | W8ApnapPlayerSelector::TargetOwnerInfo { .. }
    ) && targets.is_empty()
    {
        return Err(err(
            "w8 choose_cards_apnap target-bound player selector requires a target",
        ));
    }

    let target_ref = match map.get("target") {
        None => None,
        Some(v) => Some(exact_str(v, "w8 choose_cards_apnap `target`")?.to_string()),
    };

    let count = parse_w8_apnap_count(
        schema_version,
        map.get("count")
            .ok_or_else(|| err("w8 choose_cards_apnap missing required field `count`"))?,
    )?;

    let hidden = match map.get("hidden") {
        None => false,
        Some(v) => v
            .as_bool()
            .ok_or_else(|| err("w8 choose_cards_apnap `hidden` must be a boolean"))?,
    };

    let predicate_val = map
        .get("predicate")
        .ok_or_else(|| err("w8 choose_cards_apnap missing required field `predicate`"))?;
    let predicate = lower_object_predicate_ext(
        predicate_val,
        Some(&[zone.as_zone()]),
        None,
        None,
        schema_version,
        true,
        true,
        true,
    )?;

    let spec = W8ApnapSelectionSpec {
        schema_version,
        players,
        zone,
        predicate,
        count,
        hidden,
        action,
        target_ref,
        prompt,
    };
    spec.validate()?;
    Ok(spec)
}

/// Strictly parses only the `players` field of a `choose_cards_apnap` instruction.
pub fn parse_w8_apnap_player_selector(
    schema_version: u16,
    raw: &Value,
) -> LoweringResult<W8ApnapPlayerSelector> {
    if schema_version < MIN_W8_APNAP_SCHEMA_VERSION {
        return Err(err(format!(
            "w8 choose_cards_apnap player selector requires schema version {MIN_W8_APNAP_SCHEMA_VERSION}+"
        )));
    }
    match raw {
        Value::String(s) => match s.as_str() {
            OTHER_PLAYERS_SENTINEL => Ok(W8ApnapPlayerSelector::OtherPlayers),
            ALL_TARGETS_SENTINEL => Ok(W8ApnapPlayerSelector::AnnouncedTargets),
            other => Err(err(format!(
                "w8 choose_cards_apnap has unsupported `players` selector `{other}`"
            ))),
        },
        Value::Object(obj) => {
            require_exact_keys(
                obj,
                LAND_MAXIMIZERS_EXACT_KEYS,
                "w8 choose_cards_apnap `players` object",
            )?;
            let kind = exact_str(&obj["kind"], "w8 choose_cards_apnap `players.kind`")?;
            let sv = exact_u16(
                &obj["schema_version"],
                "w8 choose_cards_apnap `players.schema_version`",
            )?;
            if kind == LAND_COUNT_MAXIMIZERS_KIND && sv == 1 {
                Ok(W8ApnapPlayerSelector::LandCountMaximizers)
            } else {
                Err(err(format!(
                    "w8 choose_cards_apnap unsupported `players` descriptor `{kind}` v{sv}"
                )))
            }
        }
        Value::Array(arr) if arr.len() == 1 => parse_single_player_entry(&arr[0]),
        _ => Err(err("w8 choose_cards_apnap has unsupported `players` selector")),
    }
}

/// Strictly parses the `count` field of a `choose_cards_apnap` instruction.
pub fn parse_w8_apnap_count(schema_version: u16, raw: &Value) -> LoweringResult<W8ApnapCountSpec> {
    if schema_version < MIN_W8_APNAP_SCHEMA_VERSION {
        return Err(err(format!(
            "w8 choose_cards_apnap count requires schema version {MIN_W8_APNAP_SCHEMA_VERSION}+"
        )));
    }
    let spec = match raw {
        Value::Number(_) => {
            let value = exact_u16(raw, "w8 choose_cards_apnap `count`")?;
            if value == 0 {
                return Err(err("w8 choose_cards_apnap `count` must be a positive u16"));
            }
            W8ApnapCountSpec::Fixed { value }
        }
        Value::String(s) if s == CONTEXT_AMOUNT_SENTINEL => W8ApnapCountSpec::ContextAmount,
        Value::Object(obj) => {
            require_exact_keys(
                obj,
                PUBLIC_QUERY_AMOUNT_EXACT_KEYS,
                "w8 choose_cards_apnap `count` object",
            )?;
            let kind = exact_str(&obj["kind"], "w8 choose_cards_apnap `count.kind`")?;
            if kind != PUBLIC_QUERY_AMOUNT_KIND {
                return Err(err(format!(
                    "w8 choose_cards_apnap unsupported `count.kind` `{kind}`"
                )));
            }
            let sv = exact_u16(
                &obj["schema_version"],
                "w8 choose_cards_apnap `count.schema_version`",
            )?;
            let coefficient = obj["coefficient"]
                .as_i64()
                .and_then(|v| i32::try_from(v).ok())
                .ok_or_else(|| {
                    err("w8 choose_cards_apnap `count.coefficient` must be a positive i32")
                })?;
            W8ApnapCountSpec::PublicQueryEffectAmount {
                schema_version: sv,
                coefficient,
                quantity_json: obj["quantity"].clone(),
            }
        }
        _ => {
            return Err(err(
                "w8 choose_cards_apnap `count` must be a positive u16, `$context.amount`, or `public_query_effect_amount`",
            ));
        }
    };
    spec.validate()?;
    Ok(spec)
}

fn parse_single_player_entry(entry: &Value) -> LoweringResult<W8ApnapPlayerSelector> {
    match entry {
        Value::String(s) => match s.as_str() {
            CONTEXT_TARGET_SENTINEL => Ok(W8ApnapPlayerSelector::ContextTarget),
            CONTEXT_DEFENDING_PLAYER_SENTINEL => Ok(W8ApnapPlayerSelector::ContextDefendingPlayer),
            CONTEXT_PLAYER_SENTINEL => Ok(W8ApnapPlayerSelector::ContextPlayer),
            CONTEXT_PREVIOUS_CONTROLLER_SENTINEL => {
                Ok(W8ApnapPlayerSelector::ContextPreviousController)
            }
            CONTEXT_CONTROLLER_SENTINEL => Ok(W8ApnapPlayerSelector::ContextController),
            CONTROLLER_SENTINEL => Ok(W8ApnapPlayerSelector::Controller),
            other => {
                if let Some(rest) = other.strip_prefix("$target.current_controller.") {
                    let slot = parse_slot_index(rest, "target.current_controller")?;
                    Ok(W8ApnapPlayerSelector::TargetCurrentController { slot })
                } else if let Some(rest) = other.strip_prefix("$target_group.") {
                    let (group_id, slot_str) = rest.rsplit_once('.').ok_or_else(|| {
                        err(format!(
                            "w8 choose_cards_apnap malformed target group entry `{other}`"
                        ))
                    })?;
                    if !is_valid_group_id(group_id) {
                        return Err(err(format!(
                            "w8 choose_cards_apnap invalid target group id `{group_id}`"
                        )));
                    }
                    let slot = parse_slot_index(slot_str, "target_group")?;
                    Ok(W8ApnapPlayerSelector::TargetGroupMember {
                        group_id: group_id.to_string(),
                        slot,
                    })
                } else {
                    Err(err(format!(
                        "w8 choose_cards_apnap has unsupported player entry `{other}`"
                    )))
                }
            }
        },
        Value::Object(obj) => {
            require_exact_keys(
                obj,
                PLAYER_INFO_EXACT_KEYS,
                "w8 choose_cards_apnap player info",
            )?;
            let sv = exact_u16(
                &obj["schema_version"],
                "w8 choose_cards_apnap player info `schema_version`",
            )?;
            if sv != 1 {
                return Err(err(
                    "w8 choose_cards_apnap player info requires schema_version 1",
                ));
            }
            let index = exact_u16(&obj["index"], "w8 choose_cards_apnap player info `index`")?;
            let slot = u8::try_from(index).map_err(|_| {
                err("w8 choose_cards_apnap player info `index` exceeds u8 range")
            })?;
            match exact_str(&obj["kind"], "w8 choose_cards_apnap player info `kind`")? {
                TARGET_CONTROLLER_INFO_KIND => {
                    Ok(W8ApnapPlayerSelector::TargetControllerInfo { slot })
                }
                TARGET_OWNER_INFO_KIND => Ok(W8ApnapPlayerSelector::TargetOwnerInfo { slot }),
                other => Err(err(format!(
                    "w8 choose_cards_apnap unsupported player info kind `{other}`"
                ))),
            }
        }
        _ => Err(err("w8 choose_cards_apnap has unsupported player entry")),
    }
}

fn parse_zone(raw: Option<&Value>) -> LoweringResult<ApnapZone> {
    match raw.and_then(Value::as_str) {
        Some("hand") => Ok(ApnapZone::Hand),
        Some("battlefield") => Ok(ApnapZone::Battlefield),
        Some("graveyard") => Ok(ApnapZone::Graveyard),
        Some("exile") => Ok(ApnapZone::Exile),
        other => Err(err(format!(
            "w8 choose_cards_apnap has unsupported zone {other:?}"
        ))),
    }
}

fn parse_action(raw: Option<&Value>) -> LoweringResult<ApnapAction> {
    match raw.and_then(Value::as_str) {
        Some("discard") => Ok(ApnapAction::Discard),
        Some("sacrifice") => Ok(ApnapAction::Sacrifice),
        Some("exile") => Ok(ApnapAction::Exile),
        Some("return_to_hand" | "return_owner_hand") => Ok(ApnapAction::ReturnToHand),
        other => Err(err(format!(
            "w8 choose_cards_apnap has unsupported action {other:?}"
        ))),
    }
}

fn parse_slot_index(raw: &str, label: &str) -> LoweringResult<u8> {
    if raw.is_empty() || !raw.bytes().all(|b| b.is_ascii_digit()) {
        return Err(err(format!(
            "w8 choose_cards_apnap invalid {label} slot `{raw}`"
        )));
    }
    raw.parse::<u8>()
        .map_err(|_| err(format!("w8 choose_cards_apnap {label} slot `{raw}` exceeds u8")))
}

fn is_valid_group_id(id: &str) -> bool {
    !id.is_empty()
        && id
            .bytes()
            .all(|b| b.is_ascii_alphanumeric() || b == b'_' || b == b'-')
}

fn require_exact_keys(map: &Map<String, Value>, expected: &[&str], label: &str) -> LoweringResult<()> {
    for key in map.keys() {
        if !expected.contains(&key.as_str()) {
            return Err(err(format!("{label} has unexpected field `{key}`")));
        }
    }
    for key in expected {
        if !map.contains_key(*key) {
            return Err(err(format!("{label} missing required field `{key}`")));
        }
    }
    Ok(())
}

fn err(message: impl Into<String>) -> LoweringError {
    LoweringError::native(message)
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    fn base_predicate(zone: &str) -> Value {
        json!({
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
            "types_any": [],
            "zones": [zone]
        })
    }

    fn dummy_player_target() -> TargetRequirement {
        TargetRequirement::Player
    }

    #[test]
    fn rejects_schema_version_below_6() {
        let op = json!({
            "op": "choose_cards_apnap",
            "actor": "$controller",
            "players": ["$context.target"],
            "zone": "hand",
            "predicate": base_predicate("hand"),
            "count": 1,
            "hidden": true,
            "then": "discard",
            "prompt": "Discard a card."
        });
        assert!(parse_w8_apnap_selection(5, op.as_object().unwrap(), &[]).is_err());
        assert!(parse_w8_apnap_player_selector(5, &json!(["$context.target"])).is_err());
        assert!(parse_w8_apnap_count(5, &json!(1)).is_err());
    }

    #[test]
    fn parses_corpus_context_group_and_set_selectors() {
        let cases = vec![
            (
                json!(["$context.target"]),
                "hand",
                "discard",
                true,
                1,
                None,
                vec![],
                W8ApnapPlayerSelector::ContextTarget,
            ),
            (
                json!(["$context.defending_player"]),
                "battlefield",
                "sacrifice",
                false,
                2,
                None,
                vec![],
                W8ApnapPlayerSelector::ContextDefendingPlayer,
            ),
            (
                json!(["$context.player"]),
                "battlefield",
                "return_owner_hand",
                false,
                1,
                None,
                vec![],
                W8ApnapPlayerSelector::ContextPlayer,
            ),
            (
                json!(["$context.previous_controller"]),
                "battlefield",
                "sacrifice",
                false,
                1,
                None,
                vec![],
                W8ApnapPlayerSelector::ContextPreviousController,
            ),
            (
                json!(["$context.controller"]),
                "hand",
                "discard",
                true,
                1,
                None,
                vec![],
                W8ApnapPlayerSelector::ContextController,
            ),
            (
                json!("other_players"),
                "battlefield",
                "sacrifice",
                false,
                1,
                None,
                vec![],
                W8ApnapPlayerSelector::OtherPlayers,
            ),
            (
                json!(["$target.current_controller.0"]),
                "hand",
                "discard",
                true,
                1,
                None,
                vec![dummy_player_target()],
                W8ApnapPlayerSelector::TargetCurrentController { slot: 0 },
            ),
            (
                json!(["$target_group.clause_0.0"]),
                "hand",
                "discard",
                true,
                2,
                Some("$target_group.clause_0.0"),
                vec![dummy_player_target()],
                W8ApnapPlayerSelector::TargetGroupMember {
                    group_id: "clause_0".to_string(),
                    slot: 0,
                },
            ),
        ];

        for (players, zone, action, hidden, count, target, targets, expected_selector) in cases {
            let mut op = json!({
                "op": "choose_cards_apnap",
                "actor": "$controller",
                "players": players,
                "zone": zone,
                "predicate": base_predicate(zone),
                "count": count,
                "then": action,
                "prompt": "Choose."
            });
            if hidden {
                op.as_object_mut()
                    .unwrap()
                    .insert("hidden".to_string(), json!(true));
            }
            if let Some(t) = target {
                op.as_object_mut()
                    .unwrap()
                    .insert("target".to_string(), json!(t));
            }
            let parsed = parse_w8_apnap_selection(6, op.as_object().unwrap(), &targets)
                .expect("expected valid wave 8E apnap selection");
            assert_eq!(parsed.players, expected_selector);
            assert_eq!(parsed.count, W8ApnapCountSpec::Fixed { value: count });
        }
    }

    #[test]
    fn parses_structured_player_descriptors_and_rejects_bad_versions() {
        let ctrl = parse_w8_apnap_player_selector(
            6,
            &json!([{"index": 0, "kind": "target_controller_information", "schema_version": 1}]),
        )
        .unwrap();
        assert_eq!(
            ctrl,
            W8ApnapPlayerSelector::TargetControllerInfo { slot: 0 }
        );
        assert_eq!(
            ctrl.as_existing_recipient_ref(),
            Some(RecipientRef::TargetController { slot: 0 })
        );

        let owner = parse_w8_apnap_player_selector(
            6,
            &json!([{"index": 0, "kind": "target_owner_information", "schema_version": 1}]),
        )
        .unwrap();
        assert_eq!(owner, W8ApnapPlayerSelector::TargetOwnerInfo { slot: 0 });
        assert_eq!(
            owner.as_existing_recipient_ref(),
            Some(RecipientRef::TargetOwner { slot: 0 })
        );

        let lands = parse_w8_apnap_player_selector(
            6,
            &json!({"kind": "land_count_maximizers", "schema_version": 1}),
        )
        .unwrap();
        assert_eq!(lands, W8ApnapPlayerSelector::LandCountMaximizers);
        assert_eq!(lands.as_existing_recipient_ref(), None);

        assert!(
            parse_w8_apnap_player_selector(
                6,
                &json!({"kind": "land_count_maximizers", "schema_version": 2})
            )
            .is_err()
        );
        assert!(
            parse_w8_apnap_player_selector(
                6,
                &json!([{"index": 0, "kind": "target_owner_information", "schema_version": 1, "extra": true}])
            )
            .is_err()
        );
    }

    #[test]
    fn parses_all_count_shapes_and_rejects_invalid_counts() {
        assert_eq!(
            parse_w8_apnap_count(6, &json!(2)).unwrap(),
            W8ApnapCountSpec::Fixed { value: 2 }
        );
        assert_eq!(
            parse_w8_apnap_count(6, &json!("$context.amount")).unwrap(),
            W8ApnapCountSpec::ContextAmount
        );
        let pq = json!({
            "coefficient": 1,
            "kind": "public_query_effect_amount",
            "quantity": {
                "reduction": "maximum_mana_value",
                "schema_version": 2,
                "scope": "controller_zone"
            },
            "schema_version": 1
        });
        assert!(matches!(
            parse_w8_apnap_count(6, &pq).unwrap(),
            W8ApnapCountSpec::PublicQueryEffectAmount {
                schema_version: 1,
                coefficient: 1,
                ..
            }
        ));

        assert!(parse_w8_apnap_count(6, &json!(0)).is_err());
        assert!(parse_w8_apnap_count(6, &json!(-1)).is_err());
        assert!(parse_w8_apnap_count(6, &json!("$unknown")).is_err());
    }

    #[test]
    fn rejects_invalid_cross_field_combinations() {
        let hidden_battlefield = json!({
            "op": "choose_cards_apnap",
            "actor": "$controller",
            "players": ["$context.defending_player"],
            "zone": "battlefield",
            "predicate": base_predicate("battlefield"),
            "count": 1,
            "hidden": true,
            "then": "sacrifice",
            "prompt": "Sacrifice."
        });
        assert!(parse_w8_apnap_selection(6, hidden_battlefield.as_object().unwrap(), &[]).is_err());

        let discard_battlefield = json!({
            "op": "choose_cards_apnap",
            "actor": "$controller",
            "players": ["$context.player"],
            "zone": "battlefield",
            "predicate": base_predicate("battlefield"),
            "count": 1,
            "then": "discard",
            "prompt": "Discard."
        });
        assert!(parse_w8_apnap_selection(6, discard_battlefield.as_object().unwrap(), &[]).is_err());

        let bad_target_ref = json!({
            "op": "choose_cards_apnap",
            "actor": "$controller",
            "players": ["$target_group.clause_0.0"],
            "target": "$target.0",
            "zone": "hand",
            "predicate": base_predicate("hand"),
            "count": 2,
            "hidden": true,
            "then": "discard",
            "prompt": "Discard."
        });
        assert!(
            parse_w8_apnap_selection(
                6,
                bad_target_ref.as_object().unwrap(),
                &[dummy_player_target()]
            )
            .is_err()
        );

        let extra_key = json!({
            "op": "choose_cards_apnap",
            "actor": "$controller",
            "players": ["$context.target"],
            "zone": "hand",
            "predicate": base_predicate("hand"),
            "count": 1,
            "hidden": true,
            "then": "discard",
            "prompt": "Discard.",
            "unexpected": 1
        });
        assert!(parse_w8_apnap_selection(6, extra_key.as_object().unwrap(), &[]).is_err());
    }
}
