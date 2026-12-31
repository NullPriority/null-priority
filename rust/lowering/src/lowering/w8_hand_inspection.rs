//! W8_HOOKLIST:
//! Additive Wave 8E submodule for strict typed hidden-info specifications and
//! validators covering `fixed_hand_inspection`.
//!
//! Corpus audit across `np_project_v6_wave7_final/results.jsonl` and
//! `corpus_enriched_jsonl` (77 shards):
//! - `results.jsonl`: 73 cards (`blocked_native`: 72, `blocked_upstream`: 1 [`Null Summoner`]),
//!   81 op nodes.
//! - `corpus_enriched_jsonl`: 78 commander-legal cards (5 not yet in `results.jsonl`:
//!   `Collective Brutality`, `The Cruelty of Gix`, `Visage of Dread // Dread Osseosaur`,
//!   `Invasion of Gobakhan // Lightshield Array`, `Pelakka Predation // Pelakka Caverns`),
//!   87 total `op == "fixed_hand_inspection"` nodes across 10 exact sub-shapes and
//!   20 distinct predicate shapes.
//!
//! 1. Module registration in `rust/rules-runtime/src/game/lowering/mod.rs`:
//!    ```ignore
//!    pub mod w8_hand_inspection;
//!    ```
//!
//! 2. Hook sites in `rust/rules-runtime/src/game/lowering/`:
//!    - `instructions.rs:245`:
//!      `("fixed_hand_inspection", super::w7_inst_draw_hand::lower_fixed_hand_inspection_delegate)`
//!    - `w7_inst_draw_hand.rs:479` (`lower_fixed_hand_inspection_delegate`):
//!      Validate via `w8_hand_inspection::validate_fixed_hand_inspection(map, ctx.schema_version, targets)`
//!      to obtain a closed [`FixedHandInspectionSpec`] before routing to the future
//!      `Operation::InspectHandAndAct` artifact variant (still fails closed today because
//!      `Operation` has no opponent-hand reveal/look/choose/observe/play-tax variant).
//!
//! 3. Read-only reuse of `_np_rules_native::game::effects::w9_hand_inspection`:
//!    - Runtime hidden-info primitives (`RevealedHand`, `HandInspectionOffer`,
//!      `reveal_hand`, `choose_from_opponent_hand`, `exile_hand_card_until_source_leaves`)
//!      already enforce `ErrorCode::ForeignPilot` and CR 610.3.
//!    - [`FixedHandCardPredicate::to_w9_card_filter`] maps the exact representable
//!      subset into `effects::w9_hand_inspection::HandCardFilter` and returns `None`
//!      when mana-value, supertype, subtype, color, or `types_all` constraints are
//!      present so no filter constraint is ever silently dropped.
//!
//! 4. Exact observed key sets (3):
//!    - Standard (83 nodes): `["action", "inspection", "op", "player", "predicate", "target"]`
//!    - Play-tax (3 nodes): standard + `"optional_owner_play_tax"`
//!      (`Elite Spellbinder`, `Zero, Incorporeal Sensate`, `Invasion of Gobakhan // Lightshield Array`)
//!    - Defending-player observation (1 node): standard + `"defending_hand_observation_version"`
//!      (`Port Inspector`, version must be `1`)
//!
//! 5. Exact observed sub-shapes (10, totaling 87 corpus nodes):
//!    - 51 `("reveal", "discard", pred=true, "$controller", "$target.0")` (e.g. *Gix's Caress*)
//!    - 13 `("look", "observe", pred=false, "$controller", "$target.0")` (e.g. *Gitaxian Probe*)
//!    - 10 `("reveal", "exile", pred=true, "$controller", "$target.0")` (e.g. *Intimidation Tactics*)
//!    -  3 `("look", "exile", pred=true, "$controller", "$target.0", optional_owner_play_tax=2)`
//!    -  2 `("reveal", "observe", pred=false, "$controller", "$target.0")` (e.g. *Thoughtcutter Agent*)
//!    -  2 `("reveal_selected_three", "discard", pred=true, "$target.0", "$target.0")` (e.g. *Blackmail*)
//!    -  2 `("reveal", "discard_all", pred=true, "$controller", "$target.0")` (e.g. *Amnesia*, *Trapfinder's Trick*)
//!    -  2 `("look", "discard", pred=true, "$controller", "$target.0")` (e.g. *Thrull Surgeon*)
//!    -  1 `("look", "observe", pred=false, "$controller", "$context.defending_player", defending_hand_observation_version=1)` (*Port Inspector*)
//!    -  1 `("reveal", "discard", pred=true, "$controller", "$target_group.clause_0.0")` (*Render Speechless*)
//!
//! Zero card-name dispatch, zero silent fallbacks, zero modifications to existing files.

#![allow(dead_code)]

use std::collections::BTreeSet;

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

use _np_rules_native::game::artifacts::CardType;
use _np_rules_native::game::artifacts::action_targets::TargetRequirement;
use _np_rules_native::game::effects::w9_hand_inspection::HandCardFilter;

use super::context::{
    LoweringContext, LoweringResult, exact_bool, exact_str, exact_str_list,
    exact_u32,
    err,
    exact_keys as has_exact_keys,
};

pub const OP_FIXED_HAND_INSPECTION: &str = "fixed_hand_inspection";

const STANDARD_KEYS: &[&str] = &[
    "action",
    "inspection",
    "op",
    "player",
    "predicate",
    "target",
];
const PLAY_TAX_KEYS: &[&str] = &[
    "action",
    "inspection",
    "op",
    "optional_owner_play_tax",
    "player",
    "predicate",
    "target",
];
const DEFENDING_OBS_KEYS: &[&str] = &[
    "action",
    "defending_hand_observation_version",
    "inspection",
    "op",
    "player",
    "predicate",
    "target",
];

const PREDICATE_OUTER_KEYS: &[&str] = &[
    "excluded_supertypes",
    "mana_value_max",
    "mana_value_min",
    "query",
];

const QUERY_BASE_KEYS: &[&str] = &[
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

const QUERY_EXTENDED_KEYS: &[&str] = &[
    "colorless",
    "colors_all",
    "colors_any",
    "controller",
    "exclude_ref",
    "excluded_subtypes",
    "excluded_types",
    "include_phased_out",
    "keywords_all",
    "known_to_actor",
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

/// Closed visibility mode for `fixed_hand_inspection`.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum HandInspectionVisibility {
    /// Target reveals entire hand publicly to all seats.
    Reveal,
    /// Chooser looks at target's hand privately (`ErrorCode::ForeignPilot` for other seats).
    Look,
    /// Target chooses three cards from their hand to reveal publicly (*Blackmail*).
    RevealSelectedThree,
}

impl HandInspectionVisibility {
    /// Returns `true` when card identities are revealed publicly to all seats.
    pub const fn is_public(self) -> bool {
        matches!(self, Self::Reveal | Self::RevealSelectedThree)
    }

    pub const fn as_str(self) -> &'static str {
        match self {
            Self::Reveal => "reveal",
            Self::Look => "look",
            Self::RevealSelectedThree => "reveal_selected_three",
        }
    }
}

/// Closed follow-up action for `fixed_hand_inspection`.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum HandInspectionAction {
    /// Chooser picks one matching card; target discards it.
    Discard,
    /// Reveal/look only with no card movement (*Thoughtcutter Agent*, *Gitaxian Probe*, *Port Inspector*).
    Observe,
    /// Chooser picks one matching card; exile it.
    Exile,
    /// Target discards every matching card in the revealed hand (*Amnesia*, *Trapfinder's Trick*).
    DiscardAll,
}

impl HandInspectionAction {
    pub const fn as_str(self) -> &'static str {
        match self {
            Self::Discard => "discard",
            Self::Observe => "observe",
            Self::Exile => "exile",
            Self::DiscardAll => "discard_all",
        }
    }

    pub const fn requires_predicate(self) -> bool {
        !matches!(self, Self::Observe)
    }
}

/// Closed player/target binding accepted by `fixed_hand_inspection`.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum HandInspectionPlayerRef {
    /// `"$controller"`
    Controller,
    /// `"$target.0"` (generalized to a validated slot index)
    TargetSlot { slot: u8 },
    /// `"$target_group.clause_0.0"` (*Render Speechless*)
    TargetGroupClause { clause: u8, slot: u8 },
    /// `"$context.defending_player"` (*Port Inspector*)
    DefendingPlayer,
}

impl HandInspectionPlayerRef {
    pub fn parse_player(raw: &str) -> LoweringResult<Self> {
        match raw {
            "$controller" => Ok(Self::Controller),
            "$target.0" => Ok(Self::TargetSlot { slot: 0 }),
            other => Err(err(format!(
                "fixed_hand_inspection has unsupported `player` binding `{other}` (expected `$controller` or `$target.0`)"
            ))),
        }
    }

    pub fn parse_target(raw: &str) -> LoweringResult<Self> {
        match raw {
            "$target.0" => Ok(Self::TargetSlot { slot: 0 }),
            "$context.defending_player" => Ok(Self::DefendingPlayer),
            "$target_group.clause_0.0" => Ok(Self::TargetGroupClause { clause: 0, slot: 0 }),
            other => Err(err(format!(
                "fixed_hand_inspection has unsupported `target` binding `{other}`"
            ))),
        }
    }
}

/// Strict typed representation of the `predicate` object on `fixed_hand_inspection`.
///
/// Captures all 20 distinct predicate shapes observed across the 87 corpus nodes.
/// Enforces `zones == ["hand"]`, rejects unknown keys and non-null unsupported
/// query fields (`controller`, `owner`, `exclude_ref`, `known_to_actor`, `tapped`,
/// `token`, `include_phased_out`, `state_predicate`).
#[derive(Clone, Debug, Default, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct FixedHandCardPredicate {
    pub types_all: Vec<CardType>,
    pub types_any: Vec<CardType>,
    pub excluded_types: Vec<CardType>,
    pub subtypes_all: Vec<String>,
    pub subtypes_any: Vec<String>,
    pub excluded_subtypes: Vec<String>,
    pub supertypes_all: Vec<String>,
    pub excluded_supertypes: Vec<String>,
    pub colors_all: Vec<String>,
    pub colors_any: Vec<String>,
    pub keywords_all: Vec<String>,
    pub colorless: Option<bool>,
    pub mana_value_min: Option<u32>,
    pub mana_value_max: Option<u32>,
}

impl FixedHandCardPredicate {
    /// Returns `true` when this predicate accepts any card in hand.
    pub fn is_unrestricted(&self) -> bool {
        self.types_all.is_empty()
            && self.types_any.is_empty()
            && self.excluded_types.is_empty()
            && self.subtypes_all.is_empty()
            && self.subtypes_any.is_empty()
            && self.excluded_subtypes.is_empty()
            && self.supertypes_all.is_empty()
            && self.excluded_supertypes.is_empty()
            && self.colors_all.is_empty()
            && self.colors_any.is_empty()
            && self.keywords_all.is_empty()
            && self.colorless.is_none()
            && self.mana_value_min.is_none()
            && self.mana_value_max.is_none()
    }

    /// Exact lossless conversion into `effects::w9_hand_inspection::HandCardFilter`.
    ///
    /// Returns `None` if the predicate carries any constraint that `HandCardFilter`
    /// cannot express without loss (such as `mana_value_min/max`, supertypes, subtypes,
    /// colors, keywords, or `types_all` combined with other filters).
    pub(crate) fn to_w9_card_filter(&self) -> Option<HandCardFilter> {
        let has_extra = !self.subtypes_all.is_empty()
            || !self.subtypes_any.is_empty()
            || !self.excluded_subtypes.is_empty()
            || !self.supertypes_all.is_empty()
            || !self.excluded_supertypes.is_empty()
            || !self.colors_all.is_empty()
            || !self.colors_any.is_empty()
            || !self.keywords_all.is_empty()
            || self.colorless.is_some()
            || self.mana_value_min.is_some()
            || self.mana_value_max.is_some();
        if has_extra {
            return None;
        }
        if self.is_unrestricted() {
            return Some(HandCardFilter::Any);
        }
        match (
            self.types_all.as_slice(),
            self.types_any.as_slice(),
            self.excluded_types.as_slice(),
        ) {
            ([], [], [CardType::Land]) => Some(HandCardFilter::Nonland),
            ([], [], [CardType::Creature, CardType::Land])
            | ([], [], [CardType::Land, CardType::Creature]) => {
                Some(HandCardFilter::NoncreatureNonland)
            }
            ([], [], excluded) if !excluded.is_empty() => Some(HandCardFilter::NoneOfTypes {
                types: excluded.to_vec(),
            }),
            ([], any, []) if !any.is_empty() => Some(HandCardFilter::AnyOfTypes {
                types: any.to_vec(),
            }),
            _ => None,
        }
    }
}

/// Exact hidden-info-safe specification parsed from a `fixed_hand_inspection` node.
///
/// Enforces:
/// - Schema version 6+
/// - Closed key sets (standard, play-tax, or defending-hand-observation)
/// - Strict player/target binding coherence (e.g. `defending_hand_observation_version == 1`
///   iff `target == DefendingPlayer`, `optional_owner_play_tax` only on `Look` + `Exile`)
/// - Exact target-requirement arity checks
/// - Strict predicate validation (non-null required for `Discard`/`Exile`/`DiscardAll`,
///   must be `null` for `Observe`)
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct FixedHandInspectionSpec {
    pub visibility: HandInspectionVisibility,
    pub action: HandInspectionAction,
    /// Seat performing the reveal/selection (`$controller` or `$target.0` for `RevealSelectedThree`).
    pub player: HandInspectionPlayerRef,
    /// Target whose hand is inspected.
    pub target: HandInspectionPlayerRef,
    /// Card selection predicate (`None` iff `action == Observe`).
    pub predicate: Option<FixedHandCardPredicate>,
    /// Optional generic mana tax imposed when the owner casts the exiled card (*Elite Spellbinder*).
    pub optional_owner_play_tax: Option<u32>,
    /// Version marker present exclusively on defending-player hand observation (*Port Inspector*).
    pub defending_hand_observation_version: Option<u32>,
}

impl FixedHandInspectionSpec {
    /// Returns `true` when foreign seats must be rejected with `ErrorCode::ForeignPilot`
    /// before reading card identities or eligible candidates.
    pub const fn requires_foreign_pilot_guard(&self) -> bool {
        !self.visibility.is_public() || !matches!(self.action, HandInspectionAction::Observe)
    }

    /// Returns the number of cards revealed by the target prior to chooser selection.
    /// `None` means the target's entire hand.
    pub const fn reveal_card_count_limit(&self) -> Option<u8> {
        match self.visibility {
            HandInspectionVisibility::RevealSelectedThree => Some(3),
            HandInspectionVisibility::Reveal | HandInspectionVisibility::Look => None,
        }
    }

    /// Returns the exact minimal `Operation` specification gap string for fail-closed lowering.
    pub fn missing_operation_diagnostic(&self) -> String {
        format!(
            "fixed_hand_inspection (visibility={}, action={}, player={:?}, target={:?}, \
             predicate={}, optional_owner_play_tax={:?}, defending_hand_observation_version={:?}) \
             requires new artifact variant Operation::InspectHandAndAct with hidden-info-safe \
             execution via effects::w9_hand_inspection",
            self.visibility.as_str(),
            self.action.as_str(),
            self.player,
            self.target,
            self.predicate.is_some(),
            self.optional_owner_play_tax,
            self.defending_hand_observation_version,
        )
    }
}

fn require_null(map: &Map<String, Value>, key: &str, label: &str) -> LoweringResult<()> {
    match map.get(key) {
        Some(Value::Null) => Ok(()),
        Some(other) => Err(err(format!(
            "{label} field `{key}` must be null, got {other}"
        ))),
        None => Err(err(format!("{label} missing required field `{key}`"))),
    }
}

fn req_str_list(map: &Map<String, Value>, key: &str, label: &str) -> LoweringResult<Vec<String>> {
    let val = map
        .get(key)
        .ok_or_else(|| err(format!("{label} missing required field `{key}`")))?;
    exact_str_list(val, &format!("{label}.{key}"))
        .map(|items| items.into_iter().map(str::to_owned).collect())
}

fn req_opt_u32(map: &Map<String, Value>, key: &str, label: &str) -> LoweringResult<Option<u32>> {
    match map.get(key) {
        Some(Value::Null) => Ok(None),
        Some(val) => exact_u32(val, &format!("{label}.{key}")).map(Some),
        None => Err(err(format!("{label} missing required field `{key}`"))),
    }
}

fn parse_card_type(raw: &str, label: &str) -> LoweringResult<CardType> {
    match raw {
        "land" => Ok(CardType::Land),
        "creature" => Ok(CardType::Creature),
        "artifact" => Ok(CardType::Artifact),
        "enchantment" => Ok(CardType::Enchantment),
        "instant" => Ok(CardType::Instant),
        "sorcery" => Ok(CardType::Sorcery),
        "planeswalker" => Ok(CardType::Planeswalker),
        "battle" => Ok(CardType::Battle),
        "kindred" => Ok(CardType::Kindred),
        other => Err(err(format!(
            "{label} contains unsupported card type `{other}`"
        ))),
    }
}

fn parse_card_type_list(
    map: &Map<String, Value>,
    key: &str,
    label: &str,
) -> LoweringResult<Vec<CardType>> {
    req_str_list(map, key, label)?
        .into_iter()
        .map(|raw| parse_card_type(&raw, &format!("{label}.{key}")))
        .collect()
}

fn parse_color_code(raw: &str, label: &str) -> LoweringResult<String> {
    match raw {
        "W" | "U" | "B" | "R" | "G" | "C" => Ok(raw.to_owned()),
        other => Err(err(format!(
            "{label} contains unsupported color code `{other}`"
        ))),
    }
}

/// Strictly parse the `predicate` object observed on `fixed_hand_inspection`.
pub fn parse_hand_predicate(value: &Value) -> LoweringResult<FixedHandCardPredicate> {
    let label = "fixed_hand_inspection.predicate";
    let outer = value
        .as_object()
        .ok_or_else(|| err(format!("{label} must be an object")))?;
    if !has_exact_keys(outer, PREDICATE_OUTER_KEYS) {
        return Err(err(format!(
            "{label} has unexpected keys: got {:?}, expected {:?}",
            outer.keys().collect::<BTreeSet<_>>(),
            PREDICATE_OUTER_KEYS
        )));
    }
    let excluded_supertypes = req_str_list(outer, "excluded_supertypes", label)?;
    let mana_value_min = req_opt_u32(outer, "mana_value_min", label)?;
    let mana_value_max = req_opt_u32(outer, "mana_value_max", label)?;
    if let (Some(min), Some(max)) = (mana_value_min, mana_value_max) {
        if min > max {
            return Err(err(format!(
                "{label} has mana_value_min ({min}) > mana_value_max ({max})"
            )));
        }
    }

    let qlabel = "fixed_hand_inspection.predicate.query";
    let query = outer
        .get("query")
        .and_then(Value::as_object)
        .ok_or_else(|| err(format!("{qlabel} must be an object")))?;

    let is_extended = has_exact_keys(query, QUERY_EXTENDED_KEYS);
    let is_base = has_exact_keys(query, QUERY_BASE_KEYS);
    if !is_base && !is_extended {
        return Err(err(format!(
            "{qlabel} has unexpected keys: got {:?}",
            query.keys().collect::<BTreeSet<_>>()
        )));
    }

    // Closed hand-zone enforcement: `fixed_hand_inspection` only inspects hands.
    let zones = req_str_list(query, "zones", qlabel)?;
    if zones != ["hand"] {
        return Err(err(format!(
            "{qlabel}.zones must be [\"hand\"], got {zones:?}"
        )));
    }

    // Reject unsupported query fields that must remain null/false in this schema.
    for null_field in [
        "controller",
        "exclude_ref",
        "known_to_actor",
        "owner",
        "tapped",
        "token",
    ] {
        require_null(query, null_field, qlabel)?;
    }
    let include_phased_out = exact_bool(
        query
            .get("include_phased_out")
            .ok_or_else(|| err(format!("{qlabel} missing `include_phased_out`")))?,
        &format!("{qlabel}.include_phased_out"),
    )?;
    if include_phased_out {
        return Err(err(format!(
            "{qlabel}.include_phased_out must be false for hand inspection"
        )));
    }

    let types_all = parse_card_type_list(query, "types_all", qlabel)?;
    let types_any = parse_card_type_list(query, "types_any", qlabel)?;
    let excluded_types = parse_card_type_list(query, "excluded_types", qlabel)?;
    let subtypes_all = req_str_list(query, "subtypes_all", qlabel)?;
    let supertypes_all = req_str_list(query, "supertypes_all", qlabel)?;
    let keywords_all = req_str_list(query, "keywords_all", qlabel)?;
    let colors_all = req_str_list(query, "colors_all", qlabel)?
        .into_iter()
        .map(|c| parse_color_code(&c, &format!("{qlabel}.colors_all")))
        .collect::<LoweringResult<Vec<_>>>()?;
    let colors_any = req_str_list(query, "colors_any", qlabel)?
        .into_iter()
        .map(|c| parse_color_code(&c, &format!("{qlabel}.colors_any")))
        .collect::<LoweringResult<Vec<_>>>()?;

    let (subtypes_any, excluded_subtypes, colorless) = if is_extended {
        require_null(query, "state_predicate", qlabel)?;
        let colorless = match query.get("colorless") {
            Some(Value::Null) => None,
            Some(val) => Some(exact_bool(val, &format!("{qlabel}.colorless"))?),
            None => None,
        };
        (
            req_str_list(query, "subtypes_any", qlabel)?,
            req_str_list(query, "excluded_subtypes", qlabel)?,
            colorless,
        )
    } else {
        (Vec::new(), Vec::new(), None)
    };

    Ok(FixedHandCardPredicate {
        types_all,
        types_any,
        excluded_types,
        subtypes_all,
        subtypes_any,
        excluded_subtypes,
        supertypes_all,
        excluded_supertypes,
        colors_all,
        colors_any,
        keywords_all,
        colorless,
        mana_value_min,
        mana_value_max,
    })
}

fn validate_targets_for_binding(
    target: HandInspectionPlayerRef,
    targets: &[TargetRequirement],
) -> LoweringResult<()> {
    match target {
        HandInspectionPlayerRef::TargetSlot { slot: 0 } => {
            if targets.is_empty() {
                return Err(err(
                    "fixed_hand_inspection with `$target.0` requires at least one target",
                ));
            }
            match &targets[0] {
                TargetRequirement::Player | TargetRequirement::OpponentPlayer => Ok(()),
                other => Err(err(format!(
                    "fixed_hand_inspection `$target.0` must be Player or OpponentPlayer, got {other:?}"
                ))),
            }
        }
        HandInspectionPlayerRef::DefendingPlayer => {
            if !targets.is_empty() {
                return Err(err(format!(
                    "fixed_hand_inspection with `$context.defending_player` expects no targets, got {targets:?}"
                )));
            }
            Ok(())
        }
        HandInspectionPlayerRef::TargetGroupClause { clause: 0, slot: 0 } => Ok(()),
        other => Err(err(format!(
            "fixed_hand_inspection has unsupported target reference {other:?}"
        ))),
    }
}

/// Strictly validate a `fixed_hand_inspection` JSON effect node with schema-v6 gating.
pub fn validate_fixed_hand_inspection(
    map: &Map<String, Value>,
    schema_version: u16,
    targets: &[TargetRequirement],
) -> LoweringResult<FixedHandInspectionSpec> {
    if schema_version < 6 {
        return Err(err("fixed_hand_inspection requires schema version 6+"));
    }

    let is_standard = has_exact_keys(map, STANDARD_KEYS);
    let is_play_tax = has_exact_keys(map, PLAY_TAX_KEYS);
    let is_defending_obs = has_exact_keys(map, DEFENDING_OBS_KEYS);
    if !is_standard && !is_play_tax && !is_defending_obs {
        return Err(err(format!(
            "fixed_hand_inspection has unexpected keys: got {:?}",
            map.keys().collect::<BTreeSet<_>>()
        )));
    }

    let op = exact_str(
        map.get("op").ok_or_else(|| err("missing `op`"))?,
        "fixed_hand_inspection.op",
    )?;
    if op != OP_FIXED_HAND_INSPECTION {
        return Err(err(format!(
            "expected op `{OP_FIXED_HAND_INSPECTION}`, got `{op}`"
        )));
    }

    let visibility = match exact_str(
        map.get("inspection")
            .ok_or_else(|| err("missing `inspection`"))?,
        "fixed_hand_inspection.inspection",
    )? {
        "reveal" => HandInspectionVisibility::Reveal,
        "look" => HandInspectionVisibility::Look,
        "reveal_selected_three" => HandInspectionVisibility::RevealSelectedThree,
        other => {
            return Err(err(format!(
                "fixed_hand_inspection has unsupported `inspection` value `{other}`"
            )));
        }
    };

    let action = match exact_str(
        map.get("action").ok_or_else(|| err("missing `action`"))?,
        "fixed_hand_inspection.action",
    )? {
        "discard" => HandInspectionAction::Discard,
        "observe" => HandInspectionAction::Observe,
        "exile" => HandInspectionAction::Exile,
        "discard_all" => HandInspectionAction::DiscardAll,
        other => {
            return Err(err(format!(
                "fixed_hand_inspection has unsupported `action` value `{other}`"
            )));
        }
    };

    let player = HandInspectionPlayerRef::parse_player(exact_str(
        map.get("player").ok_or_else(|| err("missing `player`"))?,
        "fixed_hand_inspection.player",
    )?)?;
    let target = HandInspectionPlayerRef::parse_target(exact_str(
        map.get("target").ok_or_else(|| err("missing `target`"))?,
        "fixed_hand_inspection.target",
    )?)?;

    // Cross-field coherence checks matching the closed 10 sub-shapes.
    match visibility {
        HandInspectionVisibility::RevealSelectedThree => {
            if action != HandInspectionAction::Discard
                || player != (HandInspectionPlayerRef::TargetSlot { slot: 0 })
                || target != (HandInspectionPlayerRef::TargetSlot { slot: 0 })
            {
                return Err(err(
                    "fixed_hand_inspection `reveal_selected_three` requires action=`discard`, player=`$target.0`, target=`$target.0`",
                ));
            }
        }
        HandInspectionVisibility::Reveal | HandInspectionVisibility::Look => {
            if player != HandInspectionPlayerRef::Controller {
                return Err(err(format!(
                    "fixed_hand_inspection `{}` requires player=`$controller`, got {player:?}",
                    visibility.as_str()
                )));
            }
        }
    }

    if action == HandInspectionAction::DiscardAll && visibility != HandInspectionVisibility::Reveal
    {
        return Err(err(
            "fixed_hand_inspection `discard_all` requires inspection=`reveal`",
        ));
    }

    let raw_predicate = map
        .get("predicate")
        .ok_or_else(|| err("fixed_hand_inspection missing required field `predicate`"))?;
    let predicate = if action.requires_predicate() {
        if raw_predicate.is_null() {
            return Err(err(format!(
                "fixed_hand_inspection action `{}` requires a non-null `predicate`",
                action.as_str()
            )));
        }
        Some(parse_hand_predicate(raw_predicate)?)
    } else {
        if !raw_predicate.is_null() {
            return Err(err(
                "fixed_hand_inspection action `observe` requires `predicate` to be null",
            ));
        }
        None
    };

    let optional_owner_play_tax = if is_play_tax {
        let tax = exact_u32(
            map.get("optional_owner_play_tax")
                .ok_or_else(|| err("missing `optional_owner_play_tax`"))?,
            "fixed_hand_inspection.optional_owner_play_tax",
        )?;
        if tax == 0 {
            return Err(err(
                "fixed_hand_inspection `optional_owner_play_tax` must be positive",
            ));
        }
        if visibility != HandInspectionVisibility::Look || action != HandInspectionAction::Exile {
            return Err(err(
                "fixed_hand_inspection `optional_owner_play_tax` requires inspection=`look` and action=`exile`",
            ));
        }
        Some(tax)
    } else {
        None
    };

    let defending_hand_observation_version = if is_defending_obs {
        let ver = exact_u32(
            map.get("defending_hand_observation_version")
                .ok_or_else(|| err("missing `defending_hand_observation_version`"))?,
            "fixed_hand_inspection.defending_hand_observation_version",
        )?;
        if ver != 1 {
            return Err(err(format!(
                "fixed_hand_inspection unsupported `defending_hand_observation_version` {ver} (expected 1)"
            )));
        }
        if visibility != HandInspectionVisibility::Look
            || action != HandInspectionAction::Observe
            || target != HandInspectionPlayerRef::DefendingPlayer
        {
            return Err(err(
                "fixed_hand_inspection `defending_hand_observation_version` requires inspection=`look`, action=`observe`, target=`$context.defending_player`",
            ));
        }
        Some(ver)
    } else {
        if target == HandInspectionPlayerRef::DefendingPlayer {
            return Err(err(
                "fixed_hand_inspection target=`$context.defending_player` requires `defending_hand_observation_version: 1`",
            ));
        }
        None
    };

    validate_targets_for_binding(target, targets)?;

    Ok(FixedHandInspectionSpec {
        visibility,
        action,
        player,
        target,
        predicate,
        optional_owner_play_tax,
        defending_hand_observation_version,
    })
}

/// Validate a `fixed_hand_inspection` node against a [`LoweringContext`] and fail closed
/// with its exact typed diagnostic.
pub fn validate_and_report_fixed_hand_inspection(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
) -> LoweringResult<FixedHandInspectionSpec> {
    validate_fixed_hand_inspection(map, ctx.schema_version, targets)
}

// ---------------------------------------------------------------------------
// Wave 5 survey hits #22 / #23 / #25 (36 commander-legal cards / 37 corpus nodes)
// Strict schema-v6-gated validators & exact minimal AST gap diagnostics.
// None of these 3 families are faithfully representable on existing Operation
// variants today; all fail closed with exact minimal AST specifications.
// ---------------------------------------------------------------------------

pub const OP_INSPECT_TARGET_LIBRARY: &str = "inspect_target_library";
pub const OP_HAND_LIBRARY_REDRAW: &str = "hand_library_redraw";
pub const OP_REVEAL_COLORED_HAND_THEN_EFFECT: &str = "reveal_colored_hand_then_effect";

const INSPECT_TARGET_LIBRARY_KEYS: &[&str] = &["inspection", "op", "player", "target"];
const INSPECT_TARGET_LIBRARY_INNER_KEYS: &[&str] =
    &["count", "mode", "opponent_only", "schema_version"];

const HAND_LIBRARY_REDRAW_KEYS: &[&str] = &["actor", "op", "player", "redraw"];
const HAND_LIBRARY_REDRAW_INNER_KEYS: &[&str] = &[
    "draw_offset",
    "placement",
    "schema_version",
    "scope",
    "selection",
];

const REVEAL_COLORED_HAND_KEYS: &[&str] = &["op", "player", "reveal"];
const REVEAL_COLORED_V1_KEYS: &[&str] = &["color", "result", "schema_version"];
const REVEAL_COLORED_V2_KEYS: &[&str] = &["maximum", "result", "schema_version", "selection"];
const REVEAL_COLORED_V3_KEYS: &[&str] = &["result", "schema_version", "subtype"];

/// Closed mode for `inspect_target_library` (12 nodes / 12 commander-legal cards).
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum TargetLibraryInspectionMode {
    /// Look privately at top `count` cards without moving them (6 nodes: Dewdrop Spy,
    /// Merfolk Observer, Mishra's Bauble, Moonring Island, Rootwater Mystic, Orcish Spy,
    /// Saheeli's Silverwing).
    Look,
    /// Look privately at top `count` card(s) and optionally put into graveyard (3 nodes:
    /// Draugr Thought-Thief, Eye Spy, Lurking Informant).
    MayGraveyard,
    /// Look privately at top `count` cards and put one into graveyard (1 node: Wu Spy).
    OneGraveyard,
    /// Look privately at top `count` cards of an opponent's library and exile one (1 node:
    /// Thoughtpicker Witch).
    OneExile,
}

impl TargetLibraryInspectionMode {
    pub const fn as_str(self) -> &'static str {
        match self {
            Self::Look => "look",
            Self::MayGraveyard => "may_graveyard",
            Self::OneGraveyard => "one_graveyard",
            Self::OneExile => "one_exile",
        }
    }
}

/// Strict typed specification for `inspect_target_library` (12 corpus nodes / 12 cards).
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct InspectTargetLibrarySpec {
    pub count: u16,
    pub mode: TargetLibraryInspectionMode,
    pub opponent_only: bool,
    pub target_slot: u8,
}

impl InspectTargetLibrarySpec {
    /// Returns the exact minimal `Operation` AST gap diagnostic.
    pub fn missing_operation_diagnostic(&self) -> String {
        format!(
            "inspect_target_library (mode={}, count={}, opponent_only={}, target=${}) \
             requires new artifact variant Operation::InspectTargetLibrary \
             {{ target: u8, count: u16, mode: TargetLibraryInspectionMode, opponent_only: bool }} \
             with hidden-info ForeignPilot guard",
            self.mode.as_str(),
            self.count,
            self.opponent_only,
            self.target_slot
        )
    }
}

/// Strictly validate an `inspect_target_library` node with schema-v6 gating.
pub fn validate_inspect_target_library(
    map: &Map<String, Value>,
    schema_version: u16,
    targets: &[TargetRequirement],
) -> LoweringResult<InspectTargetLibrarySpec> {
    if schema_version < 6 {
        return Err(err("inspect_target_library requires schema version 6+"));
    }
    if !has_exact_keys(map, INSPECT_TARGET_LIBRARY_KEYS) {
        return Err(err(format!(
            "inspect_target_library has unexpected keys: got {:?}",
            map.keys().collect::<BTreeSet<_>>()
        )));
    }
    let op = exact_str(
        map.get("op").ok_or_else(|| err("missing `op`"))?,
        "inspect_target_library.op",
    )?;
    if op != OP_INSPECT_TARGET_LIBRARY {
        return Err(err(format!(
            "expected op `{OP_INSPECT_TARGET_LIBRARY}`, got `{op}`"
        )));
    }
    let player = exact_str(
        map.get("player").ok_or_else(|| err("missing `player`"))?,
        "inspect_target_library.player",
    )?;
    if player != "$controller" {
        return Err(err(format!(
            "inspect_target_library unsupported `player` `{player}` (expected `$controller`)"
        )));
    }
    let target = exact_str(
        map.get("target").ok_or_else(|| err("missing `target`"))?,
        "inspect_target_library.target",
    )?;
    if target != "$target.0" {
        return Err(err(format!(
            "inspect_target_library unsupported `target` `{target}` (expected `$target.0`)"
        )));
    }
    let inner = map
        .get("inspection")
        .and_then(Value::as_object)
        .ok_or_else(|| err("inspect_target_library.inspection must be an object"))?;
    if !has_exact_keys(inner, INSPECT_TARGET_LIBRARY_INNER_KEYS) {
        return Err(err(format!(
            "inspect_target_library.inspection has unexpected keys: got {:?}",
            inner.keys().collect::<BTreeSet<_>>()
        )));
    }
    let sv = exact_u32(
        inner
            .get("schema_version")
            .ok_or_else(|| err("missing `schema_version`"))?,
        "inspect_target_library.inspection.schema_version",
    )?;
    if sv != 1 {
        return Err(err(format!(
            "inspect_target_library unsupported inner schema_version {sv} (expected 1)"
        )));
    }
    let count_u32 = exact_u32(
        inner.get("count").ok_or_else(|| err("missing `count`"))?,
        "inspect_target_library.inspection.count",
    )?;
    let count = u16::try_from(count_u32).map_err(|_| {
        err(format!(
            "inspect_target_library count {count_u32} exceeds u16::MAX"
        ))
    })?;
    if count == 0 {
        return Err(err("inspect_target_library count must be positive"));
    }
    let opponent_only = exact_bool(
        inner
            .get("opponent_only")
            .ok_or_else(|| err("missing `opponent_only`"))?,
        "inspect_target_library.inspection.opponent_only",
    )?;
    let mode = match exact_str(
        inner.get("mode").ok_or_else(|| err("missing `mode`"))?,
        "inspect_target_library.inspection.mode",
    )? {
        "look" => TargetLibraryInspectionMode::Look,
        "may_graveyard" => TargetLibraryInspectionMode::MayGraveyard,
        "one_graveyard" => TargetLibraryInspectionMode::OneGraveyard,
        "one_exile" => TargetLibraryInspectionMode::OneExile,
        other => {
            return Err(err(format!(
                "inspect_target_library unsupported mode `{other}`"
            )));
        }
    };
    if targets.is_empty() {
        return Err(err("inspect_target_library requires a player target"));
    }
    match (&targets[0], opponent_only) {
        (TargetRequirement::OpponentPlayer, true)
        | (TargetRequirement::Player, false) => {}
        (TargetRequirement::OpponentPlayer, false) => {}
        (other, _) => {
            return Err(err(format!(
                "inspect_target_library target mismatch: target={other:?}, opponent_only={opponent_only}"
            )));
        }
    }
    Ok(InspectTargetLibrarySpec {
        count,
        mode,
        opponent_only,
        target_slot: 0,
    })
}

/// Closed player scope for `hand_library_redraw` (13 nodes / 11 cards; 10 commander-legal).
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum HandLibraryRedrawScope {
    Controller,
    AllPlayers,
    EventPlayer,
}

/// Closed card selection mode for `hand_library_redraw`.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum HandLibraryRedrawSelection {
    All,
    Any,
}

/// Closed library placement mode for `hand_library_redraw`.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum HandLibraryRedrawPlacement {
    Shuffle,
    Bottom,
}

/// Strict typed specification for `hand_library_redraw` (13 corpus nodes / 11 cards).
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct HandLibraryRedrawSpec {
    pub scope: HandLibraryRedrawScope,
    pub selection: HandLibraryRedrawSelection,
    pub placement: HandLibraryRedrawPlacement,
    pub draw_offset: u8,
}

impl HandLibraryRedrawSpec {
    /// Returns the exact minimal `Operation` AST gap diagnostic.
    pub fn missing_operation_diagnostic(&self) -> String {
        format!(
            "hand_library_redraw (scope={:?}, selection={:?}, placement={:?}, draw_offset={}) \
             requires new artifact variant Operation::HandLibraryRedraw \
             {{ scope: HandLibraryRedrawScope, selection: HandLibraryRedrawSelection, \
             placement: HandLibraryRedrawPlacement, draw_offset: u8 }}",
            self.scope, self.selection, self.placement, self.draw_offset
        )
    }
}

/// Strictly validate a `hand_library_redraw` node with schema-v6 gating.
pub fn validate_hand_library_redraw(
    map: &Map<String, Value>,
    schema_version: u16,
) -> LoweringResult<HandLibraryRedrawSpec> {
    if schema_version < 6 {
        return Err(err("hand_library_redraw requires schema version 6+"));
    }
    if !has_exact_keys(map, HAND_LIBRARY_REDRAW_KEYS) {
        return Err(err(format!(
            "hand_library_redraw has unexpected keys: got {:?}",
            map.keys().collect::<BTreeSet<_>>()
        )));
    }
    let op = exact_str(
        map.get("op").ok_or_else(|| err("missing `op`"))?,
        "hand_library_redraw.op",
    )?;
    if op != OP_HAND_LIBRARY_REDRAW {
        return Err(err(format!(
            "expected op `{OP_HAND_LIBRARY_REDRAW}`, got `{op}`"
        )));
    }
    let actor = exact_str(
        map.get("actor").ok_or_else(|| err("missing `actor`"))?,
        "hand_library_redraw.actor",
    )?;
    if actor != "$controller" {
        return Err(err(format!(
            "hand_library_redraw unsupported `actor` `{actor}` (expected `$controller`)"
        )));
    }
    let player = exact_str(
        map.get("player").ok_or_else(|| err("missing `player`"))?,
        "hand_library_redraw.player",
    )?;
    let inner = map
        .get("redraw")
        .and_then(Value::as_object)
        .ok_or_else(|| err("hand_library_redraw.redraw must be an object"))?;
    if !has_exact_keys(inner, HAND_LIBRARY_REDRAW_INNER_KEYS) {
        return Err(err(format!(
            "hand_library_redraw.redraw has unexpected keys: got {:?}",
            inner.keys().collect::<BTreeSet<_>>()
        )));
    }
    let sv = exact_u32(
        inner
            .get("schema_version")
            .ok_or_else(|| err("missing `schema_version`"))?,
        "hand_library_redraw.redraw.schema_version",
    )?;
    if sv != 1 {
        return Err(err(format!(
            "hand_library_redraw unsupported inner schema_version {sv} (expected 1)"
        )));
    }
    let scope = match exact_str(
        inner.get("scope").ok_or_else(|| err("missing `scope`"))?,
        "hand_library_redraw.redraw.scope",
    )? {
        "controller" => HandLibraryRedrawScope::Controller,
        "all_players" => HandLibraryRedrawScope::AllPlayers,
        "event_player" => HandLibraryRedrawScope::EventPlayer,
        other => {
            return Err(err(format!(
                "hand_library_redraw unsupported scope `{other}`"
            )));
        }
    };
    let expected_player = match scope {
        HandLibraryRedrawScope::EventPlayer => "$context.player",
        HandLibraryRedrawScope::Controller | HandLibraryRedrawScope::AllPlayers => "$controller",
    };
    if player != expected_player {
        return Err(err(format!(
            "hand_library_redraw scope `{scope:?}` requires player `{expected_player}`, got `{player}`"
        )));
    }
    let selection = match exact_str(
        inner
            .get("selection")
            .ok_or_else(|| err("missing `selection`"))?,
        "hand_library_redraw.redraw.selection",
    )? {
        "all" => HandLibraryRedrawSelection::All,
        "any" => HandLibraryRedrawSelection::Any,
        other => {
            return Err(err(format!(
                "hand_library_redraw unsupported selection `{other}`"
            )));
        }
    };
    let placement = match exact_str(
        inner
            .get("placement")
            .ok_or_else(|| err("missing `placement`"))?,
        "hand_library_redraw.redraw.placement",
    )? {
        "shuffle" => HandLibraryRedrawPlacement::Shuffle,
        "bottom" => HandLibraryRedrawPlacement::Bottom,
        other => {
            return Err(err(format!(
                "hand_library_redraw unsupported placement `{other}`"
            )));
        }
    };
    let draw_offset_u32 = exact_u32(
        inner
            .get("draw_offset")
            .ok_or_else(|| err("missing `draw_offset`"))?,
        "hand_library_redraw.redraw.draw_offset",
    )?;
    let draw_offset = u8::try_from(draw_offset_u32).map_err(|_| {
        err(format!(
            "hand_library_redraw draw_offset {draw_offset_u32} exceeds u8::MAX"
        ))
    })?;
    Ok(HandLibraryRedrawSpec {
        scope,
        selection,
        placement,
        draw_offset,
    })
}

/// Closed specification for `reveal_colored_hand_then_effect` (12 nodes / 12 commander-legal cards).
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum RevealColoredHandSpec {
    /// Schema v1 (10 nodes: 5 Seers + 5 Scents): reveal any number of cards of `color`,
    /// binding `selected_hand_reveal_count` into `effect_op`.
    ColoredCountTemplate { color: String, effect_op: String },
    /// Schema v2 (1 node: Vault 21: House Gambit): reveal up to `maximum` nonland cards
    /// and create Treasures for matching mana values.
    NonlandMatchingManaValueTreasures { maximum: u8 },
    /// Schema v3 (1 node: Sarkhan, Dragon Ascendant): optionally reveal a card of `subtype`
    /// and create a Treasure.
    SubtypeRevealTreasure { subtype: String },
}

impl RevealColoredHandSpec {
    /// Returns the exact minimal `Operation` AST gap diagnostic.
    pub fn missing_operation_diagnostic(&self) -> String {
        format!(
            "reveal_colored_hand_then_effect ({self:?}) requires new artifact variant \
             Operation::RevealFromHandThenEffect (self-hand reveal of matching cards feeding \
             selected_hand_reveal_count or matching-MV/subtype Treasure follow-up)"
        )
    }
}

/// Strictly validate a `reveal_colored_hand_then_effect` node with schema-v6 gating.
pub fn validate_reveal_colored_hand_then_effect(
    map: &Map<String, Value>,
    schema_version: u16,
) -> LoweringResult<RevealColoredHandSpec> {
    if schema_version < 6 {
        return Err(err(
            "reveal_colored_hand_then_effect requires schema version 6+",
        ));
    }
    if !has_exact_keys(map, REVEAL_COLORED_HAND_KEYS) {
        return Err(err(format!(
            "reveal_colored_hand_then_effect has unexpected keys: got {:?}",
            map.keys().collect::<BTreeSet<_>>()
        )));
    }
    let op = exact_str(
        map.get("op").ok_or_else(|| err("missing `op`"))?,
        "reveal_colored_hand_then_effect.op",
    )?;
    if op != OP_REVEAL_COLORED_HAND_THEN_EFFECT {
        return Err(err(format!(
            "expected op `{OP_REVEAL_COLORED_HAND_THEN_EFFECT}`, got `{op}`"
        )));
    }
    let player = exact_str(
        map.get("player").ok_or_else(|| err("missing `player`"))?,
        "reveal_colored_hand_then_effect.player",
    )?;
    if player != "$controller" {
        return Err(err(format!(
            "reveal_colored_hand_then_effect unsupported `player` `{player}` (expected `$controller`)"
        )));
    }
    let reveal = map
        .get("reveal")
        .and_then(Value::as_object)
        .ok_or_else(|| err("reveal_colored_hand_then_effect.reveal must be an object"))?;
    let sv = exact_u32(
        reveal
            .get("schema_version")
            .ok_or_else(|| err("missing `schema_version`"))?,
        "reveal_colored_hand_then_effect.reveal.schema_version",
    )?;
    match sv {
        1 => {
            if !has_exact_keys(reveal, REVEAL_COLORED_V1_KEYS) {
                return Err(err(format!(
                    "reveal_colored_hand_then_effect v1 unexpected keys: got {:?}",
                    reveal.keys().collect::<BTreeSet<_>>()
                )));
            }
            let color = parse_color_code(
                exact_str(
                    reveal.get("color").ok_or_else(|| err("missing `color`"))?,
                    "reveal_colored_hand_then_effect.reveal.color",
                )?,
                "reveal_colored_hand_then_effect.reveal.color",
            )?;
            let result = reveal
                .get("result")
                .and_then(Value::as_object)
                .ok_or_else(|| err("reveal_colored_hand_then_effect v1 result must be an object"))?;
            let kind = exact_str(
                result.get("kind").ok_or_else(|| err("missing `kind`"))?,
                "reveal_colored_hand_then_effect.reveal.result.kind",
            )?;
            if kind != "colored_hand_result_template" {
                return Err(err(format!(
                    "reveal_colored_hand_then_effect v1 unsupported result kind `{kind}`"
                )));
            }
            let effect = result
                .get("effect")
                .and_then(Value::as_object)
                .ok_or_else(|| err("reveal_colored_hand_then_effect v1 effect must be an object"))?;
            let effect_op = exact_str(
                effect.get("op").ok_or_else(|| err("missing `effect.op`"))?,
                "reveal_colored_hand_then_effect.reveal.result.effect.op",
            )?
            .to_owned();
            if !matches!(
                effect_op.as_str(),
                "modify_stats_until_end_of_turn" | "life" | "damage" | "counter_unless_pay"
            ) {
                return Err(err(format!(
                    "reveal_colored_hand_then_effect v1 unsupported effect op `{effect_op}`"
                )));
            }
            Ok(RevealColoredHandSpec::ColoredCountTemplate { color, effect_op })
        }
        2 => {
            if !has_exact_keys(reveal, REVEAL_COLORED_V2_KEYS) {
                return Err(err(format!(
                    "reveal_colored_hand_then_effect v2 unexpected keys: got {:?}",
                    reveal.keys().collect::<BTreeSet<_>>()
                )));
            }
            let selection = exact_str(
                reveal
                    .get("selection")
                    .ok_or_else(|| err("missing `selection`"))?,
                "reveal_colored_hand_then_effect.reveal.selection",
            )?;
            let result = exact_str(
                reveal
                    .get("result")
                    .ok_or_else(|| err("missing `result`"))?,
                "reveal_colored_hand_then_effect.reveal.result",
            )?;
            if selection != "nonland" || result != "matching_mana_value_treasures" {
                return Err(err(format!(
                    "reveal_colored_hand_then_effect v2 unsupported selection/result ({selection}, {result})"
                )));
            }
            let max_u32 = exact_u32(
                reveal
                    .get("maximum")
                    .ok_or_else(|| err("missing `maximum`"))?,
                "reveal_colored_hand_then_effect.reveal.maximum",
            )?;
            let maximum = u8::try_from(max_u32).map_err(|_| {
                err(format!(
                    "reveal_colored_hand_then_effect v2 maximum {max_u32} exceeds u8::MAX"
                ))
            })?;
            Ok(RevealColoredHandSpec::NonlandMatchingManaValueTreasures { maximum })
        }
        3 => {
            if !has_exact_keys(reveal, REVEAL_COLORED_V3_KEYS) {
                return Err(err(format!(
                    "reveal_colored_hand_then_effect v3 unexpected keys: got {:?}",
                    reveal.keys().collect::<BTreeSet<_>>()
                )));
            }
            let result = exact_str(
                reveal
                    .get("result")
                    .ok_or_else(|| err("missing `result`"))?,
                "reveal_colored_hand_then_effect.reveal.result",
            )?;
            if result != "treasure" {
                return Err(err(format!(
                    "reveal_colored_hand_then_effect v3 unsupported result `{result}`"
                )));
            }
            let subtype = exact_str(
                reveal
                    .get("subtype")
                    .ok_or_else(|| err("missing `subtype`"))?,
                "reveal_colored_hand_then_effect.reveal.subtype",
            )?
            .to_owned();
            if subtype.is_empty() {
                return Err(err(
                    "reveal_colored_hand_then_effect v3 subtype must be non-empty",
                ));
            }
            Ok(RevealColoredHandSpec::SubtypeRevealTreasure { subtype })
        }
        other => Err(err(format!(
            "reveal_colored_hand_then_effect unsupported inner schema_version {other}"
        ))),
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    fn nonland_predicate() -> Value {
        json!({
            "excluded_supertypes": [],
            "mana_value_max": null,
            "mana_value_min": null,
            "query": {
                "colors_all": [],
                "colors_any": [],
                "controller": null,
                "exclude_ref": null,
                "excluded_types": ["land"],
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
                "zones": ["hand"]
            }
        })
    }

    #[test]
    fn validates_gixs_caress_and_maps_to_w9_nonland_filter() {
        let gix = json!({
            "op": "fixed_hand_inspection",
            "inspection": "reveal",
            "action": "discard",
            "player": "$controller",
            "target": "$target.0",
            "predicate": nonland_predicate(),
        });
        let spec = validate_fixed_hand_inspection(
            gix.as_object().unwrap(),
            6,
            &[TargetRequirement::OpponentPlayer],
        )
        .unwrap();
        assert_eq!(spec.visibility, HandInspectionVisibility::Reveal);
        assert_eq!(spec.action, HandInspectionAction::Discard);
        assert_eq!(spec.player, HandInspectionPlayerRef::Controller);
        assert_eq!(spec.target, HandInspectionPlayerRef::TargetSlot { slot: 0 });
        assert!(spec.requires_foreign_pilot_guard());
        assert_eq!(spec.reveal_card_count_limit(), None);
        assert_eq!(
            spec.predicate.as_ref().unwrap().to_w9_card_filter(),
            Some(HandCardFilter::Nonland)
        );
    }

    #[test]
    fn validates_thoughtcutter_agent_observe_and_enforces_null_predicate() {
        let agent = json!({
            "op": "fixed_hand_inspection",
            "inspection": "reveal",
            "action": "observe",
            "player": "$controller",
            "target": "$target.0",
            "predicate": null,
        });
        let spec = validate_fixed_hand_inspection(
            agent.as_object().unwrap(),
            6,
            &[TargetRequirement::Player],
        )
        .unwrap();
        assert_eq!(spec.visibility, HandInspectionVisibility::Reveal);
        assert_eq!(spec.action, HandInspectionAction::Observe);
        assert_eq!(spec.predicate, None);
        assert!(!spec.requires_foreign_pilot_guard());

        let bad_obs = json!({
            "op": "fixed_hand_inspection",
            "inspection": "reveal",
            "action": "observe",
            "player": "$controller",
            "target": "$target.0",
            "predicate": nonland_predicate(),
        });
        assert!(
            validate_fixed_hand_inspection(
                bad_obs.as_object().unwrap(),
                6,
                &[TargetRequirement::Player],
            )
            .is_err()
        );
    }

    #[test]
    fn validates_port_inspector_play_tax_blackmail_and_render_speechless() {
        // Port Inspector
        let port = json!({
            "op": "fixed_hand_inspection",
            "inspection": "look",
            "action": "observe",
            "player": "$controller",
            "target": "$context.defending_player",
            "predicate": null,
            "defending_hand_observation_version": 1,
        });
        let port_spec = validate_fixed_hand_inspection(port.as_object().unwrap(), 6, &[]).unwrap();
        assert_eq!(port_spec.target, HandInspectionPlayerRef::DefendingPlayer);
        assert_eq!(port_spec.defending_hand_observation_version, Some(1));
        assert!(port_spec.requires_foreign_pilot_guard());

        // Elite Spellbinder / Zero / Invasion of Gobakhan
        let spellbinder = json!({
            "op": "fixed_hand_inspection",
            "inspection": "look",
            "action": "exile",
            "player": "$controller",
            "target": "$target.0",
            "predicate": nonland_predicate(),
            "optional_owner_play_tax": 2,
        });
        let sb_spec = validate_fixed_hand_inspection(
            spellbinder.as_object().unwrap(),
            6,
            &[TargetRequirement::OpponentPlayer],
        )
        .unwrap();
        assert_eq!(sb_spec.optional_owner_play_tax, Some(2));
        assert!(sb_spec.requires_foreign_pilot_guard());

        // Blackmail
        let blackmail = json!({
            "op": "fixed_hand_inspection",
            "inspection": "reveal_selected_three",
            "action": "discard",
            "player": "$target.0",
            "target": "$target.0",
            "predicate": {
                "excluded_supertypes": [],
                "mana_value_max": null,
                "mana_value_min": null,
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
                    "types_any": [],
                    "zones": ["hand"]
                }
            },
        });
        let bm_spec = validate_fixed_hand_inspection(
            blackmail.as_object().unwrap(),
            6,
            &[TargetRequirement::Player],
        )
        .unwrap();
        assert_eq!(bm_spec.reveal_card_count_limit(), Some(3));
        assert_eq!(
            bm_spec.predicate.as_ref().unwrap().to_w9_card_filter(),
            Some(HandCardFilter::Any)
        );

        // Render Speechless
        let render = json!({
            "op": "fixed_hand_inspection",
            "inspection": "reveal",
            "action": "discard",
            "player": "$controller",
            "target": "$target_group.clause_0.0",
            "predicate": nonland_predicate(),
        });
        let rs_spec = validate_fixed_hand_inspection(render.as_object().unwrap(), 6, &[]).unwrap();
        assert_eq!(
            rs_spec.target,
            HandInspectionPlayerRef::TargetGroupClause { clause: 0, slot: 0 }
        );
    }

    #[test]
    fn extended_subtype_predicate_parses_and_does_not_lossy_convert() {
        let trapfinders = json!({
            "op": "fixed_hand_inspection",
            "inspection": "reveal",
            "action": "discard_all",
            "player": "$controller",
            "target": "$target.0",
            "predicate": {
                "excluded_supertypes": [],
                "mana_value_max": null,
                "mana_value_min": null,
                "query": {
                    "colorless": null,
                    "colors_all": [],
                    "colors_any": [],
                    "controller": null,
                    "exclude_ref": null,
                    "excluded_subtypes": [],
                    "excluded_types": [],
                    "include_phased_out": false,
                    "keywords_all": [],
                    "known_to_actor": null,
                    "owner": null,
                    "state_predicate": null,
                    "subtypes_all": [],
                    "subtypes_any": ["trap"],
                    "supertypes_all": [],
                    "tapped": null,
                    "token": null,
                    "types_all": [],
                    "types_any": [],
                    "zones": ["hand"]
                }
            },
        });
        let spec = validate_fixed_hand_inspection(
            trapfinders.as_object().unwrap(),
            6,
            &[TargetRequirement::Player],
        )
        .unwrap();
        let pred = spec.predicate.unwrap();
        assert_eq!(pred.subtypes_any, vec!["trap".to_string()]);
        assert_eq!(pred.to_w9_card_filter(), None);
    }

    #[test]
    fn enforces_v6_gating_and_rejects_malformed_shapes() {
        let gix = json!({
            "op": "fixed_hand_inspection",
            "inspection": "reveal",
            "action": "discard",
            "player": "$controller",
            "target": "$target.0",
            "predicate": nonland_predicate(),
        });
        // Schema version < 6 rejected
        let err = validate_fixed_hand_inspection(
            gix.as_object().unwrap(),
            5,
            &[TargetRequirement::OpponentPlayer],
        )
        .unwrap_err();
        assert!(err.message.contains("schema version 6+"));

        // Wrong zone rejected
        let mut wrong_zone = gix.clone();
        wrong_zone["predicate"]["query"]["zones"] = json!(["battlefield"]);
        assert!(
            validate_fixed_hand_inspection(
                wrong_zone.as_object().unwrap(),
                6,
                &[TargetRequirement::OpponentPlayer],
            )
            .is_err()
        );

        // Missing defending_hand_observation_version rejected
        let missing_ver = json!({
            "op": "fixed_hand_inspection",
            "inspection": "look",
            "action": "observe",
            "player": "$controller",
            "target": "$context.defending_player",
            "predicate": null,
        });
        assert!(validate_fixed_hand_inspection(missing_ver.as_object().unwrap(), 6, &[]).is_err());

        // Play tax on reveal/discard rejected
        let mut bad_tax = gix.clone();
        bad_tax
            .as_object_mut()
            .unwrap()
            .insert("optional_owner_play_tax".into(), json!(2));
        assert!(
            validate_fixed_hand_inspection(
                bad_tax.as_object().unwrap(),
                6,
                &[TargetRequirement::OpponentPlayer],
            )
            .is_err()
        );

        // Extra unknown key rejected
        let mut extra_key = gix;
        extra_key
            .as_object_mut()
            .unwrap()
            .insert("extra".into(), json!(true));
        assert!(
            validate_fixed_hand_inspection(
                extra_key.as_object().unwrap(),
                6,
                &[TargetRequirement::OpponentPlayer],
            )
            .is_err()
        );
    }

    #[test]
    fn validates_inspect_target_library_shapes_and_gates_v6() {
        let look = json!({
            "op": "inspect_target_library",
            "player": "$controller",
            "target": "$target.0",
            "inspection": { "schema_version": 1, "mode": "look", "count": 1, "opponent_only": false }
        });
        assert!(
            validate_inspect_target_library(
                look.as_object().unwrap(),
                5,
                &[TargetRequirement::Player],
            )
            .is_err()
        );
        let spec = validate_inspect_target_library(
            look.as_object().unwrap(),
            6,
            &[TargetRequirement::Player],
        )
        .unwrap();
        assert_eq!(spec.mode, TargetLibraryInspectionMode::Look);
        assert_eq!(spec.count, 1);
        assert!(!spec.opponent_only);

        let exile = json!({
            "op": "inspect_target_library",
            "player": "$controller",
            "target": "$target.0",
            "inspection": { "schema_version": 1, "mode": "one_exile", "count": 2, "opponent_only": true }
        });
        let ex_spec = validate_inspect_target_library(
            exile.as_object().unwrap(),
            6,
            &[TargetRequirement::OpponentPlayer],
        )
        .unwrap();
        assert_eq!(ex_spec.mode, TargetLibraryInspectionMode::OneExile);
        assert_eq!(ex_spec.count, 2);
        assert!(ex_spec.opponent_only);
        assert!(
            validate_inspect_target_library(
                exile.as_object().unwrap(),
                6,
                &[TargetRequirement::Player],
            )
            .is_err()
        );
    }

    #[test]
    fn validates_hand_library_redraw_shapes_and_gates_v6() {
        let valakut = json!({
            "op": "hand_library_redraw",
            "actor": "$controller",
            "player": "$controller",
            "redraw": {
                "schema_version": 1,
                "scope": "controller",
                "selection": "any",
                "placement": "bottom",
                "draw_offset": 1
            }
        });
        assert!(validate_hand_library_redraw(valakut.as_object().unwrap(), 5).is_err());
        let spec = validate_hand_library_redraw(valakut.as_object().unwrap(), 6).unwrap();
        assert_eq!(spec.scope, HandLibraryRedrawScope::Controller);
        assert_eq!(spec.selection, HandLibraryRedrawSelection::Any);
        assert_eq!(spec.placement, HandLibraryRedrawPlacement::Bottom);
        assert_eq!(spec.draw_offset, 1);

        let puzzle_box = json!({
            "op": "hand_library_redraw",
            "actor": "$controller",
            "player": "$context.player",
            "redraw": {
                "schema_version": 1,
                "scope": "event_player",
                "selection": "all",
                "placement": "bottom",
                "draw_offset": 0
            }
        });
        let pb_spec = validate_hand_library_redraw(puzzle_box.as_object().unwrap(), 6).unwrap();
        assert_eq!(pb_spec.scope, HandLibraryRedrawScope::EventPlayer);
    }

    #[test]
    fn validates_reveal_colored_hand_then_effect_v1_v2_v3() {
        let scent = json!({
            "op": "reveal_colored_hand_then_effect",
            "player": "$controller",
            "reveal": {
                "schema_version": 1,
                "color": "W",
                "result": {
                    "kind": "colored_hand_result_template",
                    "schema_version": 1,
                    "target_schema": null,
                    "effect": {
                        "op": "life",
                        "player": "$controller",
                        "delta": { "kind": "selected_hand_reveal_count", "coefficient": 2, "schema_version": 1 }
                    }
                }
            }
        });
        assert!(validate_reveal_colored_hand_then_effect(scent.as_object().unwrap(), 5).is_err());
        assert_eq!(
            validate_reveal_colored_hand_then_effect(scent.as_object().unwrap(), 6).unwrap(),
            RevealColoredHandSpec::ColoredCountTemplate {
                color: "W".to_owned(),
                effect_op: "life".to_owned(),
            }
        );

        let vault21 = json!({
            "op": "reveal_colored_hand_then_effect",
            "player": "$controller",
            "reveal": {
                "schema_version": 2,
                "selection": "nonland",
                "maximum": 5,
                "result": "matching_mana_value_treasures"
            }
        });
        assert_eq!(
            validate_reveal_colored_hand_then_effect(vault21.as_object().unwrap(), 6).unwrap(),
            RevealColoredHandSpec::NonlandMatchingManaValueTreasures { maximum: 5 }
        );

        let sarkhan = json!({
            "op": "reveal_colored_hand_then_effect",
            "player": "$controller",
            "reveal": {
                "schema_version": 3,
                "subtype": "dragon",
                "result": "treasure"
            }
        });
        assert_eq!(
            validate_reveal_colored_hand_then_effect(sarkhan.as_object().unwrap(), 6).unwrap(),
            RevealColoredHandSpec::SubtypeRevealTreasure {
                subtype: "dragon".to_owned(),
            }
        );
    }
}
