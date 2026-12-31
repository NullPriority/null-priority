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
use _np_rules_native::game::effects::private_selection::hand_inspection::HandCardFilter;

use crate::lowering::context::{
    LoweringContext, LoweringResult, err, exact_bool, exact_keys as has_exact_keys, exact_str,
    exact_str_list, exact_u32,
};

pub(crate) const OP_FIXED_HAND_INSPECTION: &str = "fixed_hand_inspection";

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
pub(crate) enum HandInspectionVisibility {
    /// Target reveals entire hand publicly to all seats.
    Reveal,
    /// Chooser looks at target's hand privately (`ErrorCode::ForeignPilot` for other seats).
    Look,
    /// Target chooses three cards from their hand to reveal publicly (*Blackmail*).
    RevealSelectedThree,
}

impl HandInspectionVisibility {
    /// Returns `true` when card identities are revealed publicly to all seats.
    pub(crate) const fn is_public(self) -> bool {
        matches!(self, Self::Reveal | Self::RevealSelectedThree)
    }

    pub(crate) const fn as_str(self) -> &'static str {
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
pub(crate) enum HandInspectionAction {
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
    pub(crate) const fn as_str(self) -> &'static str {
        match self {
            Self::Discard => "discard",
            Self::Observe => "observe",
            Self::Exile => "exile",
            Self::DiscardAll => "discard_all",
        }
    }

    pub(crate) const fn requires_predicate(self) -> bool {
        !matches!(self, Self::Observe)
    }
}

/// Closed player/target binding accepted by `fixed_hand_inspection`.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub(crate) enum HandInspectionPlayerRef {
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
    pub(crate) fn parse_player(raw: &str) -> LoweringResult<Self> {
        match raw {
            "$controller" => Ok(Self::Controller),
            "$target.0" => Ok(Self::TargetSlot { slot: 0 }),
            other => Err(err(format!(
                "fixed_hand_inspection has unsupported `player` binding `{other}` (expected `$controller` or `$target.0`)"
            ))),
        }
    }

    pub(crate) fn parse_target(raw: &str) -> LoweringResult<Self> {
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
pub(crate) struct FixedHandCardPredicate {
    pub(crate) types_all: Vec<CardType>,
    pub(crate) types_any: Vec<CardType>,
    pub(crate) excluded_types: Vec<CardType>,
    pub(crate) subtypes_all: Vec<String>,
    pub(crate) subtypes_any: Vec<String>,
    pub(crate) excluded_subtypes: Vec<String>,
    pub(crate) supertypes_all: Vec<String>,
    pub(crate) excluded_supertypes: Vec<String>,
    pub(crate) colors_all: Vec<String>,
    pub(crate) colors_any: Vec<String>,
    pub(crate) keywords_all: Vec<String>,
    pub(crate) colorless: Option<bool>,
    pub(crate) mana_value_min: Option<u32>,
    pub(crate) mana_value_max: Option<u32>,
}

impl FixedHandCardPredicate {
    /// Returns `true` when this predicate accepts any card in hand.
    pub(crate) fn is_unrestricted(&self) -> bool {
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
pub(crate) struct FixedHandInspectionSpec {
    pub(crate) visibility: HandInspectionVisibility,
    pub(crate) action: HandInspectionAction,
    /// Seat performing the reveal/selection (`$controller` or `$target.0` for `RevealSelectedThree`).
    pub(crate) player: HandInspectionPlayerRef,
    /// Target whose hand is inspected.
    pub(crate) target: HandInspectionPlayerRef,
    /// Card selection predicate (`None` iff `action == Observe`).
    pub(crate) predicate: Option<FixedHandCardPredicate>,
    /// Optional generic mana tax imposed when the owner casts the exiled card (*Elite Spellbinder*).
    pub(crate) optional_owner_play_tax: Option<u32>,
    /// Version marker present exclusively on defending-player hand observation (*Port Inspector*).
    pub(crate) defending_hand_observation_version: Option<u32>,
}

impl FixedHandInspectionSpec {
    /// Returns `true` when foreign seats must be rejected with `ErrorCode::ForeignPilot`
    /// before reading card identities or eligible candidates.
    pub(crate) const fn requires_foreign_pilot_guard(&self) -> bool {
        !self.visibility.is_public() || !matches!(self.action, HandInspectionAction::Observe)
    }

    /// Returns the number of cards revealed by the target prior to chooser selection.
    /// `None` means the target's entire hand.
    pub(crate) const fn reveal_card_count_limit(&self) -> Option<u8> {
        match self.visibility {
            HandInspectionVisibility::RevealSelectedThree => Some(3),
            HandInspectionVisibility::Reveal | HandInspectionVisibility::Look => None,
        }
    }

    /// Returns the exact minimal `Operation` specification gap string for fail-closed lowering.
    pub(crate) fn missing_operation_diagnostic(&self) -> String {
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

pub(crate) fn parse_color_code(raw: &str, label: &str) -> LoweringResult<String> {
    match raw {
        "W" | "U" | "B" | "R" | "G" | "C" => Ok(raw.to_owned()),
        other => Err(err(format!(
            "{label} contains unsupported color code `{other}`"
        ))),
    }
}

/// Strictly parse the `predicate` object observed on `fixed_hand_inspection`.
pub(crate) fn parse_hand_predicate(value: &Value) -> LoweringResult<FixedHandCardPredicate> {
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
pub(crate) fn validate_fixed_hand_inspection(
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
pub(crate) fn validate_and_report_fixed_hand_inspection(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
) -> LoweringResult<FixedHandInspectionSpec> {
    validate_fixed_hand_inspection(map, ctx.schema_version, targets)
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

}
