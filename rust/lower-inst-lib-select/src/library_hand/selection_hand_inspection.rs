#![allow(dead_code)]

#[allow(unused_imports)]
use np_card_program::OperationValidateExt;
use std::collections::BTreeSet;

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

use np_card_program::artifacts::action_targets::TargetRequirement;
use np_card_program::artifacts::instruction::Operation;
use np_card_program::artifacts::{ColoredHandFollowup, ManaColor, TokenDefinition};

use np_lowering_input::context::{
    LoweringContext, LoweringResult, err, exact_bool, exact_i32, exact_keys as has_exact_keys,
    exact_str, exact_u32,
};
use crate::library_hand::inspection_hand_inspection::parse_color_code;
// ---------------------------------------------------------------------------
// Wave 5 survey hits #22 / #23 / #25 (36 commander-legal cards / 37 corpus nodes)
// Strict schema-v6-gated validators & exact minimal AST gap diagnostics.
// None of these 3 families are faithfully representable on existing Operation
// variants today; all fail closed with exact minimal AST specifications.
// ---------------------------------------------------------------------------

pub const OP_INSPECT_TARGET_LIBRARY: &str = "inspect_target_library";
pub const CAP_INSPECT_TARGET_LIBRARY: &str = "library.inspect.fixed_target_player";
pub const CAP_REVALIDATE_RESOLUTION: &str = "target.revalidate_resolution";
pub const CAP_DESTINATION_REPLACEMENT: &str = "zone.change.destination_replacement";
pub const OP_HAND_LIBRARY_REDRAW: &str = "hand_library_redraw";
pub const OP_REVEAL_COLORED_HAND_THEN_EFFECT: &str = "reveal_colored_hand_then_effect";

const INSPECT_TARGET_LIBRARY_KEYS: &[&str] = &["inspection", "op", "player", "target"];
const INSPECT_TARGET_LIBRARY_INNER_KEYS: &[&str] =
    &["count", "mode", "opponent_only", "schema_version"];
const INSPECT_TARGET_LIBRARY_MIN_COUNT: u16 = 1;
const INSPECT_TARGET_LIBRARY_MAX_COUNT: u16 = 3;
const INSPECT_TARGET_LIBRARY_CAPABILITIES_LOOK: &[&str] = &[
    CAP_INSPECT_TARGET_LIBRARY,
    CAP_REVALIDATE_RESOLUTION,
];
const INSPECT_TARGET_LIBRARY_CAPABILITIES_MOVE: &[&str] = &[
    CAP_INSPECT_TARGET_LIBRARY,
    CAP_REVALIDATE_RESOLUTION,
    CAP_DESTINATION_REPLACEMENT,
];
const INSPECT_TARGET_LIBRARY_EVENTS: &[(&str, &str)] = &[
    ("resolve", "stack"),
    ("activate", "battlefield"),
    ("permanent.enter.self", "battlefield"),
];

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
    /// Look privately at top `count` cards without moving them (7 nodes: Dewdrop Spy,
    /// Merfolk Observer, Mishra's Bauble, Moonring Island, Orcish Spy, Rootwater Mystic,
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
    /// Returns the closed capability set required by this inspection mode.
    pub const fn required_capabilities(&self) -> &'static [&'static str] {
        match self.mode {
            TargetLibraryInspectionMode::Look => INSPECT_TARGET_LIBRARY_CAPABILITIES_LOOK,
            TargetLibraryInspectionMode::MayGraveyard
            | TargetLibraryInspectionMode::OneGraveyard
            | TargetLibraryInspectionMode::OneExile => INSPECT_TARGET_LIBRARY_CAPABILITIES_MOVE,
        }
    }

    /// Validates the closed `TargetLibraryInspectionSpec` invariants shared by
    /// lowering and future artifact construction.
    pub fn validate_invariants(&self) -> LoweringResult<()> {
        if !(INSPECT_TARGET_LIBRARY_MIN_COUNT..=INSPECT_TARGET_LIBRARY_MAX_COUNT)
            .contains(&self.count)
        {
            return Err(err(format!(
                "inspect_target_library count {} must be within {}..={}",
                self.count, INSPECT_TARGET_LIBRARY_MIN_COUNT, INSPECT_TARGET_LIBRARY_MAX_COUNT
            )));
        }
        if self.mode == TargetLibraryInspectionMode::MayGraveyard && self.count != 1 {
            return Err(err(format!(
                "inspect_target_library mode `may_graveyard` requires count=1, got {}",
                self.count
            )));
        }
        if self.target_slot != 0 {
            return Err(err(format!(
                "inspect_target_library target_slot must be 0, got {}",
                self.target_slot
            )));
        }
        Ok(())
    }

    /// Returns the exact minimal `Operation` AST gap and registry/runtime request.
    pub fn missing_operation_diagnostic(&self) -> String {
        format!(
            "inspect_target_library (mode={}, count={}, opponent_only={}, viewer=$controller, \
             owner=$target.{}, capabilities={:?}) requires: (1) new artifact variant \
             Operation::InspectTargetLibrary {{ target: u8, count: u16, \
             mode: TargetLibraryInspectionMode, opponent_only: bool }} with hidden-info \
             ForeignPilot guard (viewer=$controller != owner=$target.{}; never fall back to \
             controller's library on illegal target); (2) cross-seat library inspection support \
             in state/private_domains.rs (inspect_private_domain rejects actor != owner) and \
             state/library.rs (library_knowledge keyed by ObjectId instead of (ObjectId, SeatId) \
             and checks card.owner == look.viewer); (3) OPCODE_TABLE registration for \
             `inspect_target_library` in lowering/instructions.rs",
            self.mode.as_str(),
            self.count,
            self.opponent_only,
            self.target_slot,
            self.required_capabilities(),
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
    if !(INSPECT_TARGET_LIBRARY_MIN_COUNT..=INSPECT_TARGET_LIBRARY_MAX_COUNT).contains(&count) {
        return Err(err(format!(
            "inspect_target_library count {count} must be within {}..={}",
            INSPECT_TARGET_LIBRARY_MIN_COUNT, INSPECT_TARGET_LIBRARY_MAX_COUNT
        )));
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
    if targets.len() != 1 {
        return Err(err(format!(
            "inspect_target_library requires exactly 1 player target, got {}",
            targets.len()
        )));
    }
    match (&targets[0], opponent_only) {
        (TargetRequirement::OpponentPlayer, true) | (TargetRequirement::Player, false) => {}
        (other, _) => {
            return Err(err(format!(
                "inspect_target_library target mismatch: target={other:?}, opponent_only={opponent_only}"
            )));
        }
    }
    let spec = InspectTargetLibrarySpec {
        count,
        mode,
        opponent_only,
        target_slot: 0,
    };
    spec.validate_invariants()?;
    Ok(spec)
}

/// Strictly validate an `inspect_target_library` node against schema version,
/// ability event/zone, required capabilities, and viewer/target separation, then
/// fail closed with the exact missing `Operation::InspectTargetLibrary` and
/// registry/runtime request. Matches `instructions.rs::Handler` signature so the
/// registry owner can wire `("inspect_target_library", lower_inspect_target_library)`.
pub fn lower_inspect_target_library(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    let spec = validate_inspect_target_library(map, ctx.schema_version, targets)?;
    let ability = ctx
        .current_ability
        .ok_or_else(|| err("inspect_target_library requires an enclosing ability context"))?;
    if !INSPECT_TARGET_LIBRARY_EVENTS
        .contains(&(ability.event.as_str(), ability.active_zone.as_str()))
    {
        return Err(err(format!(
            "inspect_target_library unsupported (event, active_zone)=({}, {})",
            ability.event, ability.active_zone
        )));
    }
    for cap in spec.required_capabilities() {
        if !ctx.has_capability(cap) {
            return Err(err(format!(
                "inspect_target_library lacks required capability `{cap}`"
            )));
        }
    }
    let mode = match spec.mode {
        TargetLibraryInspectionMode::Look => {
            np_card_program::artifacts::instruction::TargetLibraryInspectionMode::Look
        }
        TargetLibraryInspectionMode::MayGraveyard => {
            np_card_program::artifacts::instruction::TargetLibraryInspectionMode::MayGraveyard
        }
        TargetLibraryInspectionMode::OneGraveyard => {
            np_card_program::artifacts::instruction::TargetLibraryInspectionMode::OneGraveyard
        }
        TargetLibraryInspectionMode::OneExile => {
            np_card_program::artifacts::instruction::TargetLibraryInspectionMode::OneExile
        }
    };
    let op = Operation::InspectTargetLibrary {
        target: spec.target_slot,
        count: spec.count,
        mode,
        opponent_only: spec.opponent_only,
    };
    op.validate()
        .map_err(|e| err(format!("inspect_target_library produced invalid operation: {e}")))?;
    Ok(op)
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

const CAP_REVEAL_COLORED_COUNT_RESULT: &str = "hand.reveal.colored_count_result";
const CAP_REVEAL_COLORED_COUNT_ACTIVATION: &str = "hand.reveal.colored_count_activation";
const CAP_REVEAL_MATCHING_NONLAND_MV: &str = "hand.reveal.matching_nonland_mana_value";
const CAP_REVEAL_OPTIONAL_BEHOLD_DRAGON: &str = "trigger.etb.optional_behold_dragon_create_treasure";
const CAP_TOKEN_FIXED_DEFINITION: &str = "token.creation.fixed_definition";
const CAP_MANA_ACTIVATED_FIXED_OUTPUT: &str = "mana.activated.fixed_output";

const REVEAL_RESULT_KEYS: &[&str] = &["effect", "kind", "schema_version", "target_schema"];
const REVEAL_COUNT_KEYS: &[&str] = &["coefficient", "kind", "schema_version"];
const REVEAL_LIFE_EFFECT_KEYS: &[&str] = &["delta", "op", "player"];
const REVEAL_MODIFY_STATS_KEYS: &[&str] = &["card", "op", "power", "toughness"];
const REVEAL_DAMAGE_KEYS: &[&str] = &["amount", "op", "source", "target"];
const REVEAL_COUNTER_UNLESS_PAY_KEYS: &[&str] = &["cost", "op", "player", "schema_version", "stack"];
const REVEAL_COUNTER_COST_KEYS: &[&str] = &["B", "C", "G", "GENERIC", "R", "U", "W"];

/// Reveal any number of matching cards from the trigger controller's hand.
pub fn lower_optional_colored_hand_shrink(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
) -> LoweringResult<Operation> {
    let invalid = || err("Color-count shrink requires the exact optional entry trigger and creature target");
    let color = map.get("colored_hand_reveal_shrink").and_then(|spec| spec.get("color"))
        .and_then(Value::as_str).ok_or_else(invalid)?;
    if ctx.schema_version < 6 || ctx.instruction_child_depth != 0 || ctx.current_mode.is_some()
        || !ctx.current_ability.is_some_and(|ability| ability.event == "permanent.enter.self"
            && ability.active_zone == "battlefield" && ability.effects.len() == 1
            && ability.modes.is_empty())
        || !matches!(targets, [TargetRequirement::Creature])
        || !["hand.reveal.colored_count_trigger_shrink", "hand.reveal.colored_count_result",
             "continuous.resolution.fixed_characteristics_until_end_of_turn", "target.revalidate_resolution"]
            .iter().all(|capability| ctx.has_capability(capability))
        || serde_json::json!({
            "op":"choose_objects", "card":"$target.0", "colored_hand_reveal_shrink_version":1,
            "colored_hand_reveal_shrink":{
                "color":color,"controller":"$controller","optional":true,
                "power_coeff":-1,"toughness_coeff":-1
            }
        }).as_object() != Some(map)
    {
        return Err(invalid());
    }
    let color = parse_mana_color(color)?;
    if color == ManaColor::Colorless {
        return Err(invalid());
    }
    Ok(Operation::RevealColoredHandThenEffect {
        color: Some(color),
        followup: ColoredHandFollowup::ModifyTargetStatsUntilEndOfTurn {
            target: 0, power_coefficient: -1, toughness_coefficient: -1,
        },
    })
}

fn parse_mana_color(code: &str) -> LoweringResult<ManaColor> {
    match code {
        "W" => Ok(ManaColor::White),
        "U" => Ok(ManaColor::Blue),
        "B" => Ok(ManaColor::Black),
        "R" => Ok(ManaColor::Red),
        "G" => Ok(ManaColor::Green),
        other => Err(err(format!(
            "reveal_colored_hand_then_effect unsupported color `{other}`"
        ))),
    }
}

fn parse_selected_hand_reveal_count(value: &Value, label: &str) -> LoweringResult<i32> {
    let map = value
        .as_object()
        .ok_or_else(|| err(format!("{label} must be a selected_hand_reveal_count object")))?;
    if !has_exact_keys(map, REVEAL_COUNT_KEYS) {
        return Err(err(format!(
            "{label} has unexpected keys: got {:?}",
            map.keys().collect::<BTreeSet<_>>()
        )));
    }
    let kind = exact_str(
        map.get("kind").ok_or_else(|| err("missing `kind`"))?,
        label,
    )?;
    if kind != "selected_hand_reveal_count" {
        return Err(err(format!(
            "{label} expected kind `selected_hand_reveal_count`, got `{kind}`"
        )));
    }
    let sv = exact_u32(
        map.get("schema_version")
            .ok_or_else(|| err("missing `schema_version`"))?,
        label,
    )?;
    if sv != 1 {
        return Err(err(format!(
            "{label} unsupported schema_version {sv} (expected 1)"
        )));
    }
    exact_i32(
        map.get("coefficient")
            .ok_or_else(|| err("missing `coefficient`"))?,
        label,
    )
}

/// Lower a `reveal_colored_hand_then_effect` node (12 commander-legal cards):
/// - v1 (5 Scents + 5 Seers): `Operation::RevealColoredHandThenEffect` with `color: Some(_)`
/// - v2 (*Vault 21: House Gambit*): `MatchingManaValueTreasures` + canonical Treasure token
/// - v3 (*Sarkhan, Dragon Ascendant*): `BeholdSubtypeTreasure` + canonical Treasure token
pub fn lower_reveal_colored_hand_then_effect(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
    lower_predefined_treasure_token: fn(&LoweringContext<'_>, &mut Vec<TokenDefinition>) -> LoweringResult<np_card_program::artifacts::CardId>,
) -> LoweringResult<Operation> {
    let spec = validate_reveal_colored_hand_then_effect(map, ctx.schema_version)?;
    let ability = ctx.current_ability.ok_or_else(|| {
        err("reveal_colored_hand_then_effect requires an enclosing ability context")
    })?;
    let op = match spec {
        RevealColoredHandSpec::ColoredCountTemplate { color, effect_op } => {
            match (ability.event.as_str(), ability.active_zone.as_str()) {
                ("resolve", "stack") => {}
                ("activate", "battlefield") => {
                    if !ctx.has_capability(CAP_REVEAL_COLORED_COUNT_ACTIVATION) {
                        return Err(err(format!(
                            "reveal_colored_hand_then_effect activation lacks `{CAP_REVEAL_COLORED_COUNT_ACTIVATION}`"
                        )));
                    }
                }
                (event, zone) => {
                    return Err(err(format!(
                        "reveal_colored_hand_then_effect v1 unsupported (event, active_zone)=({event}, {zone})"
                    )));
                }
            }
            if !ctx.has_capability(CAP_REVEAL_COLORED_COUNT_RESULT) {
                return Err(err(format!(
                    "reveal_colored_hand_then_effect v1 lacks `{CAP_REVEAL_COLORED_COUNT_RESULT}`"
                )));
            }
            let mana_color = parse_mana_color(&color)?;
            let reveal = map
                .get("reveal")
                .and_then(Value::as_object)
                .ok_or_else(|| err("reveal_colored_hand_then_effect.reveal must be an object"))?;
            let result = reveal
                .get("result")
                .and_then(Value::as_object)
                .ok_or_else(|| err("reveal_colored_hand_then_effect v1 result must be an object"))?;
            if !has_exact_keys(result, REVEAL_RESULT_KEYS) {
                return Err(err(format!(
                    "reveal_colored_hand_then_effect v1 result unexpected keys: got {:?}",
                    result.keys().collect::<BTreeSet<_>>()
                )));
            }
            let result_sv = exact_u32(
                result
                    .get("schema_version")
                    .ok_or_else(|| err("missing `schema_version`"))?,
                "reveal_colored_hand_then_effect.reveal.result.schema_version",
            )?;
            if result_sv != 1 {
                return Err(err(format!(
                    "reveal_colored_hand_then_effect v1 result unsupported schema_version {result_sv}"
                )));
            }
            let effect = result
                .get("effect")
                .and_then(Value::as_object)
                .ok_or_else(|| err("reveal_colored_hand_then_effect v1 effect must be an object"))?;
            let target_schema = result.get("target_schema");
            let followup = match effect_op.as_str() {
                "life" => {
                    if !has_exact_keys(effect, REVEAL_LIFE_EFFECT_KEYS) {
                        return Err(err("reveal_colored_hand_then_effect life unexpected keys"));
                    }
                    if exact_str(
                        effect.get("player").ok_or_else(|| err("missing `player`"))?,
                        "reveal_colored_hand_then_effect.life.player",
                    )? != "$controller"
                    {
                        return Err(err(
                            "reveal_colored_hand_then_effect life requires player `$controller`",
                        ));
                    }
                    if !target_schema.is_some_and(Value::is_null) || !targets.is_empty() {
                        return Err(err(
                            "reveal_colored_hand_then_effect life must be untargeted",
                        ));
                    }
                    let coefficient = parse_selected_hand_reveal_count(
                        effect.get("delta").ok_or_else(|| err("missing `delta`"))?,
                        "reveal_colored_hand_then_effect.life.delta",
                    )?;
                    ColoredHandFollowup::GainLife { coefficient }
                }
                "modify_stats_until_end_of_turn" => {
                    if !has_exact_keys(effect, REVEAL_MODIFY_STATS_KEYS) {
                        return Err(err(
                            "reveal_colored_hand_then_effect modify_stats unexpected keys",
                        ));
                    }
                    if exact_str(
                        effect.get("card").ok_or_else(|| err("missing `card`"))?,
                        "reveal_colored_hand_then_effect.modify_stats.card",
                    )? != "$target.0"
                    {
                        return Err(err(
                            "reveal_colored_hand_then_effect modify_stats requires card `$target.0`",
                        ));
                    }
                    if !target_schema.is_some_and(Value::is_object) || targets.len() != 1 {
                        return Err(err(
                            "reveal_colored_hand_then_effect modify_stats requires exactly 1 target",
                        ));
                    }
                    let power_coefficient = parse_selected_hand_reveal_count(
                        effect.get("power").ok_or_else(|| err("missing `power`"))?,
                        "reveal_colored_hand_then_effect.modify_stats.power",
                    )?;
                    let toughness_coefficient = parse_selected_hand_reveal_count(
                        effect
                            .get("toughness")
                            .ok_or_else(|| err("missing `toughness`"))?,
                        "reveal_colored_hand_then_effect.modify_stats.toughness",
                    )?;
                    ColoredHandFollowup::ModifyTargetStatsUntilEndOfTurn {
                        target: 0,
                        power_coefficient,
                        toughness_coefficient,
                    }
                }
                "damage" => {
                    if !has_exact_keys(effect, REVEAL_DAMAGE_KEYS) {
                        return Err(err("reveal_colored_hand_then_effect damage unexpected keys"));
                    }
                    if exact_str(
                        effect.get("source").ok_or_else(|| err("missing `source`"))?,
                        "reveal_colored_hand_then_effect.damage.source",
                    )? != "$source"
                        || exact_str(
                            effect.get("target").ok_or_else(|| err("missing `target`"))?,
                            "reveal_colored_hand_then_effect.damage.target",
                        )? != "$target.0"
                    {
                        return Err(err(
                            "reveal_colored_hand_then_effect damage requires source `$source` and target `$target.0`",
                        ));
                    }
                    if !target_schema.is_some_and(Value::is_object) || targets.len() != 1 {
                        return Err(err(
                            "reveal_colored_hand_then_effect damage requires exactly 1 target",
                        ));
                    }
                    let coefficient = parse_selected_hand_reveal_count(
                        effect.get("amount").ok_or_else(|| err("missing `amount`"))?,
                        "reveal_colored_hand_then_effect.damage.amount",
                    )?;
                    ColoredHandFollowup::DealDamage {
                        target: 0,
                        coefficient,
                    }
                }
                "counter_unless_pay" => {
                    if !has_exact_keys(effect, REVEAL_COUNTER_UNLESS_PAY_KEYS) {
                        return Err(err(
                            "reveal_colored_hand_then_effect counter_unless_pay unexpected keys",
                        ));
                    }
                    let effect_sv = exact_u32(
                        effect
                            .get("schema_version")
                            .ok_or_else(|| err("missing `schema_version`"))?,
                        "reveal_colored_hand_then_effect.counter_unless_pay.schema_version",
                    )?;
                    if effect_sv != 2 {
                        return Err(err(format!(
                            "reveal_colored_hand_then_effect counter_unless_pay unsupported schema_version {effect_sv}"
                        )));
                    }
                    if exact_str(
                        effect.get("player").ok_or_else(|| err("missing `player`"))?,
                        "reveal_colored_hand_then_effect.counter_unless_pay.player",
                    )? != "$target.current_controller.0"
                        || exact_str(
                            effect.get("stack").ok_or_else(|| err("missing `stack`"))?,
                            "reveal_colored_hand_then_effect.counter_unless_pay.stack",
                        )? != "$target.0"
                    {
                        return Err(err(
                            "reveal_colored_hand_then_effect counter_unless_pay requires stack `$target.0` and player `$target.current_controller.0`",
                        ));
                    }
                    if !target_schema.is_some_and(Value::is_object) || targets.len() != 1 {
                        return Err(err(
                            "reveal_colored_hand_then_effect counter_unless_pay requires exactly 1 target",
                        ));
                    }
                    let cost = effect
                        .get("cost")
                        .and_then(Value::as_object)
                        .ok_or_else(|| {
                            err("reveal_colored_hand_then_effect counter_unless_pay cost must be an object")
                        })?;
                    if !has_exact_keys(cost, REVEAL_COUNTER_COST_KEYS) {
                        return Err(err(
                            "reveal_colored_hand_then_effect counter_unless_pay cost unexpected keys",
                        ));
                    }
                    for key in ["W", "U", "B", "R", "G", "C"] {
                        let amount = exact_u32(
                            cost.get(key).ok_or_else(|| err("missing colored cost key"))?,
                            "reveal_colored_hand_then_effect.counter_unless_pay.cost",
                        )?;
                        if amount != 0 {
                            return Err(err(format!(
                                "reveal_colored_hand_then_effect counter_unless_pay requires {key}=0"
                            )));
                        }
                    }
                    let raw_coeff = parse_selected_hand_reveal_count(
                        cost.get("GENERIC")
                            .ok_or_else(|| err("missing `GENERIC` cost"))?,
                        "reveal_colored_hand_then_effect.counter_unless_pay.cost.GENERIC",
                    )?;
                    let generic_coefficient = u32::try_from(raw_coeff).map_err(|_| {
                        err("reveal_colored_hand_then_effect counter_unless_pay coefficient must be non-negative")
                    })?;
                    ColoredHandFollowup::CounterUnlessPay {
                        target: 0,
                        generic_coefficient,
                    }
                }
                other => {
                    return Err(err(format!(
                        "reveal_colored_hand_then_effect v1 unsupported effect op `{other}`"
                    )));
                }
            };
            Operation::RevealColoredHandThenEffect {
                color: Some(mana_color),
                followup,
            }
        }
        RevealColoredHandSpec::NonlandMatchingManaValueTreasures { maximum } => {
            if (ability.event.as_str(), ability.active_zone.as_str())
                != ("saga.chapter.3", "battlefield")
            {
                return Err(err(format!(
                    "reveal_colored_hand_then_effect v2 unsupported (event, active_zone)=({}, {})",
                    ability.event, ability.active_zone
                )));
            }
            for cap in [
                CAP_REVEAL_MATCHING_NONLAND_MV,
                CAP_TOKEN_FIXED_DEFINITION,
                CAP_MANA_ACTIVATED_FIXED_OUTPUT,
            ] {
                if !ctx.has_capability(cap) {
                    return Err(err(format!(
                        "reveal_colored_hand_then_effect v2 lacks `{cap}`"
                    )));
                }
            }
            if !targets.is_empty() {
                return Err(err(
                    "reveal_colored_hand_then_effect v2 must be untargeted",
                ));
            }
            if maximum == 0 || maximum > 5 {
                return Err(err(format!(
                    "reveal_colored_hand_then_effect v2 maximum {maximum} must be in 1..=5"
                )));
            }
            let treasure_token =
                lower_predefined_treasure_token(ctx, derivatives)?;
            Operation::RevealColoredHandThenEffect {
                color: None,
                followup: ColoredHandFollowup::MatchingManaValueTreasures {
                    maximum,
                    treasure_token,
                },
            }
        }
        RevealColoredHandSpec::SubtypeRevealTreasure { subtype } => {
            if (ability.event.as_str(), ability.active_zone.as_str())
                != ("permanent.enter.self", "battlefield")
            {
                return Err(err(format!(
                    "reveal_colored_hand_then_effect v3 unsupported (event, active_zone)=({}, {})",
                    ability.event, ability.active_zone
                )));
            }
            for cap in [
                CAP_REVEAL_OPTIONAL_BEHOLD_DRAGON,
                CAP_TOKEN_FIXED_DEFINITION,
                CAP_MANA_ACTIVATED_FIXED_OUTPUT,
            ] {
                if !ctx.has_capability(cap) {
                    return Err(err(format!(
                        "reveal_colored_hand_then_effect v3 lacks `{cap}`"
                    )));
                }
            }
            if !targets.is_empty() {
                return Err(err(
                    "reveal_colored_hand_then_effect v3 must be untargeted",
                ));
            }
            let treasure_token =
                lower_predefined_treasure_token(ctx, derivatives)?;
            Operation::RevealColoredHandThenEffect {
                color: None,
                followup: ColoredHandFollowup::BeholdSubtypeTreasure {
                    subtype,
                    treasure_token,
                },
            }
        }
    };
    op.validate()
        .map_err(|e| err(format!("reveal_colored_hand_then_effect produced invalid operation: {e}")))?;
    Ok(op)
}


#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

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
    fn inspect_target_library_enforces_count_bounds_and_mode_constraints() {
        for (count, mode, opponent_only, target, expected_mode) in [
            (1, "look", false, TargetRequirement::Player, TargetLibraryInspectionMode::Look),
            (3, "look", false, TargetRequirement::Player, TargetLibraryInspectionMode::Look),
            (1, "look", true, TargetRequirement::OpponentPlayer, TargetLibraryInspectionMode::Look),
            (
                1,
                "may_graveyard",
                false,
                TargetRequirement::Player,
                TargetLibraryInspectionMode::MayGraveyard,
            ),
            (
                2,
                "one_graveyard",
                false,
                TargetRequirement::Player,
                TargetLibraryInspectionMode::OneGraveyard,
            ),
            (
                2,
                "one_exile",
                true,
                TargetRequirement::OpponentPlayer,
                TargetLibraryInspectionMode::OneExile,
            ),
        ] {
            let node = json!({
                "op": "inspect_target_library",
                "player": "$controller",
                "target": "$target.0",
                "inspection": {
                    "schema_version": 1,
                    "mode": mode,
                    "count": count,
                    "opponent_only": opponent_only
                }
            });
            let spec = validate_inspect_target_library(
                node.as_object().unwrap(),
                6,
                &[target],
            )
            .unwrap();
            assert_eq!(spec.mode, expected_mode);
            assert_eq!(spec.count, count);
            assert_eq!(spec.opponent_only, opponent_only);
            assert_eq!(spec.target_slot, 0);
        }

        // Reject count 0, count 4, may_graveyard with count 2, unknown mode, inner sv != 1.
        for bad in [
            json!({
                "op": "inspect_target_library",
                "player": "$controller",
                "target": "$target.0",
                "inspection": { "schema_version": 1, "mode": "look", "count": 0, "opponent_only": false }
            }),
            json!({
                "op": "inspect_target_library",
                "player": "$controller",
                "target": "$target.0",
                "inspection": { "schema_version": 1, "mode": "look", "count": 4, "opponent_only": false }
            }),
            json!({
                "op": "inspect_target_library",
                "player": "$controller",
                "target": "$target.0",
                "inspection": { "schema_version": 1, "mode": "may_graveyard", "count": 2, "opponent_only": false }
            }),
            json!({
                "op": "inspect_target_library",
                "player": "$controller",
                "target": "$target.0",
                "inspection": { "schema_version": 1, "mode": "reorder", "count": 3, "opponent_only": false }
            }),
            json!({
                "op": "inspect_target_library",
                "player": "$controller",
                "target": "$target.0",
                "inspection": { "schema_version": 2, "mode": "look", "count": 1, "opponent_only": false }
            }),
            json!({
                "op": "inspect_target_library",
                "player": "$controller",
                "target": "$target.0",
                "extra": true,
                "inspection": { "schema_version": 1, "mode": "look", "count": 1, "opponent_only": false }
            }),
            json!({
                "op": "inspect_target_library",
                "player": "$controller",
                "target": "$target.0",
                "inspection": { "schema_version": 1, "mode": "look", "count": 1, "opponent_only": false, "extra": true }
            }),
        ] {
            assert!(
                validate_inspect_target_library(
                    bad.as_object().unwrap(),
                    6,
                    &[TargetRequirement::Player],
                )
                .is_err(),
                "expected malformed inspect_target_library to fail closed: {bad}"
            );
        }
    }

    #[test]
    fn inspect_target_library_enforces_authorized_viewer_and_target_isolation() {
        let base_any = json!({
            "op": "inspect_target_library",
            "player": "$controller",
            "target": "$target.0",
            "inspection": { "schema_version": 1, "mode": "look", "count": 1, "opponent_only": false }
        });

        // Viewer must stay `$controller` (never rebound to `$target.0` or opponent).
        let wrong_viewer = json!({
            "op": "inspect_target_library",
            "player": "$target.0",
            "target": "$target.0",
            "inspection": { "schema_version": 1, "mode": "look", "count": 1, "opponent_only": false }
        });
        assert!(
            validate_inspect_target_library(
                wrong_viewer.as_object().unwrap(),
                6,
                &[TargetRequirement::Player],
            )
            .is_err()
        );

        // Target owner must stay `$target.0` (never silently fall back to `$controller`).
        let self_target = json!({
            "op": "inspect_target_library",
            "player": "$controller",
            "target": "$controller",
            "inspection": { "schema_version": 1, "mode": "look", "count": 1, "opponent_only": false }
        });
        assert!(
            validate_inspect_target_library(
                self_target.as_object().unwrap(),
                6,
                &[TargetRequirement::Player],
            )
            .is_err()
        );

        // Target arity and relation must match exactly.
        assert!(
            validate_inspect_target_library(base_any.as_object().unwrap(), 6, &[]).is_err()
        );
        assert!(
            validate_inspect_target_library(
                base_any.as_object().unwrap(),
                6,
                &[TargetRequirement::Player, TargetRequirement::Player],
            )
            .is_err()
        );
        assert!(
            validate_inspect_target_library(
                base_any.as_object().unwrap(),
                6,
                &[TargetRequirement::OpponentPlayer],
            )
            .is_err()
        );
        assert!(
            validate_inspect_target_library(
                base_any.as_object().unwrap(),
                6,
                &[TargetRequirement::Creature],
            )
            .is_err()
        );

        // Destination replacement capability is required iff mode moves a card.
        let look_spec = InspectTargetLibrarySpec {
            count: 1,
            mode: TargetLibraryInspectionMode::Look,
            opponent_only: false,
            target_slot: 0,
        };
        assert_eq!(
            look_spec.required_capabilities(),
            &[CAP_INSPECT_TARGET_LIBRARY, CAP_REVALIDATE_RESOLUTION]
        );
        for moving_mode in [
            TargetLibraryInspectionMode::MayGraveyard,
            TargetLibraryInspectionMode::OneGraveyard,
            TargetLibraryInspectionMode::OneExile,
        ] {
            let spec = InspectTargetLibrarySpec {
                count: 1,
                mode: moving_mode,
                opponent_only: false,
                target_slot: 0,
            };
            assert_eq!(
                spec.required_capabilities(),
                &[
                    CAP_INSPECT_TARGET_LIBRARY,
                    CAP_REVALIDATE_RESOLUTION,
                    CAP_DESTINATION_REPLACEMENT,
                ]
            );
        }
    }

    #[test]
    fn lower_inspect_target_library_gates_context_capabilities_and_reports_missing_variant() {
        use np_lowering_input::input::{AbilityIR, CardProgram, CardRecord};

        let record = CardRecord::default();
        let program = CardProgram::default();
        let mut derivatives = Vec::new();

        let make_ability = |event: &str, active_zone: &str, caps: &[&str]| AbilityIR {
            event: event.to_owned(),
            active_zone: active_zone.to_owned(),
            capability_dependencies: caps.iter().map(|c| (*c).to_owned()).collect(),
            ..AbilityIR::default()
        };

        let look_node = json!({
            "op": "inspect_target_library",
            "player": "$controller",
            "target": "$target.0",
            "inspection": { "schema_version": 1, "mode": "look", "count": 1, "opponent_only": false }
        });
        let exile_node = json!({
            "op": "inspect_target_library",
            "player": "$controller",
            "target": "$target.0",
            "inspection": { "schema_version": 1, "mode": "one_exile", "count": 2, "opponent_only": true }
        });

        let look_caps = [CAP_INSPECT_TARGET_LIBRARY, CAP_REVALIDATE_RESOLUTION];
        let move_caps = [
            CAP_INSPECT_TARGET_LIBRARY,
            CAP_REVALIDATE_RESOLUTION,
            CAP_DESTINATION_REPLACEMENT,
        ];

        // Schema v5 fails closed even with valid capabilities.
        let ab_ok = make_ability("activate", "battlefield", &look_caps);
        let ctx_v5 = LoweringContext {
            current_ability: Some(&ab_ok),
            ..LoweringContext::new(&record, &program, 5)
        };
        assert!(
            lower_inspect_target_library(
                &ctx_v5,
                look_node.as_object().unwrap(),
                &[TargetRequirement::Player],
                &mut derivatives,
            )
            .unwrap_err()
            .message
            .contains("schema version 6+")
        );

        // Missing capability fails closed before emitting missing-variant request.
        let ab_missing_cap = make_ability("activate", "battlefield", &[CAP_INSPECT_TARGET_LIBRARY]);
        let ctx_missing_cap = LoweringContext {
            current_ability: Some(&ab_missing_cap),
            ..LoweringContext::new(&record, &program, 6)
        };
        assert!(
            lower_inspect_target_library(
                &ctx_missing_cap,
                look_node.as_object().unwrap(),
                &[TargetRequirement::Player],
                &mut derivatives,
            )
            .unwrap_err()
            .message
            .contains(CAP_REVALIDATE_RESOLUTION)
        );

        let ab_no_repl = make_ability("activate", "battlefield", &look_caps);
        let ctx_no_repl = LoweringContext {
            current_ability: Some(&ab_no_repl),
            ..LoweringContext::new(&record, &program, 6)
        };
        assert!(
            lower_inspect_target_library(
                &ctx_no_repl,
                exile_node.as_object().unwrap(),
                &[TargetRequirement::OpponentPlayer],
                &mut derivatives,
            )
            .unwrap_err()
            .message
            .contains(CAP_DESTINATION_REPLACEMENT)
        );

        // Unsupported event/zone fails closed.
        let ab_bad_event = make_ability("creature.dies.self", "battlefield", &look_caps);
        let ctx_bad_event = LoweringContext {
            current_ability: Some(&ab_bad_event),
            ..LoweringContext::new(&record, &program, 6)
        };
        assert!(
            lower_inspect_target_library(
                &ctx_bad_event,
                look_node.as_object().unwrap(),
                &[TargetRequirement::Player],
                &mut derivatives,
            )
            .unwrap_err()
            .message
            .contains("unsupported (event, active_zone)")
        );

        // Valid v6 look (ETB) and one_exile (activate) lower to Operation::InspectTargetLibrary.
        for (event, zone, node, targets, caps, expected_count, expected_mode, expected_opp) in [
            (
                "permanent.enter.self",
                "battlefield",
                &look_node,
                vec![TargetRequirement::Player],
                &look_caps[..],
                1u16,
                np_card_program::artifacts::instruction::TargetLibraryInspectionMode::Look,
                false,
            ),
            (
                "activate",
                "battlefield",
                &exile_node,
                vec![TargetRequirement::OpponentPlayer],
                &move_caps[..],
                2u16,
                np_card_program::artifacts::instruction::TargetLibraryInspectionMode::OneExile,
                true,
            ),
        ] {
            let ab = make_ability(event, zone, caps);
            let ctx = LoweringContext {
                current_ability: Some(&ab),
                ..LoweringContext::new(&record, &program, 6)
            };
            let op = lower_inspect_target_library(
                &ctx,
                node.as_object().unwrap(),
                &targets,
                &mut derivatives,
            )
            .unwrap();
            assert_eq!(
                op,
                Operation::InspectTargetLibrary {
                    target: 0,
                    count: expected_count,
                    mode: expected_mode,
                    opponent_only: expected_opp,
                }
            );
            assert!(derivatives.is_empty());
        }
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

    #[test]
    fn lowers_reveal_colored_hand_then_effect_v1_v2_v3_and_rejects_bad_shapes() {
        use np_lowering_input::input::{AbilityIR, CardProgram, CardRecord};

        let record = CardRecord {
            oracle_id: "8d83d816-518c-4557-a3c4-0255f772c57a".to_owned(),
            ..CardRecord::default()
        };
        let program = CardProgram::default();
        let make_ab = |event: &str, active_zone: &str, caps: &[&str]| AbilityIR {
            key: format!("ab:{event}"),
            event: event.to_owned(),
            active_zone: active_zone.to_owned(),
            capability_dependencies: caps.iter().map(|c| (*c).to_owned()).collect(),
            ..AbilityIR::default()
        };

        // v1: Scent of Jasmine (life, untargeted spell)
        let jasmine = json!({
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
        let ab_spell = make_ab("resolve", "stack", &[CAP_REVEAL_COLORED_COUNT_RESULT]);
        let mut ctx = LoweringContext {
            current_ability: Some(&ab_spell),
            current_instruction_index: Some(0),
            ..LoweringContext::new(&record, &program, 6)
        };
        let mut derivatives = Vec::new();
        assert_eq!(
            lower_reveal_colored_hand_then_effect(&ctx, jasmine.as_object().unwrap(), &[], &mut derivatives, crate::test_support::test_treasure_token).unwrap(),
            Operation::RevealColoredHandThenEffect {
                color: Some(ManaColor::White),
                followup: ColoredHandFollowup::GainLife { coefficient: 2 },
            }
        );
        assert!(derivatives.is_empty());

        // v1: Brine Seer (counter_unless_pay, activated)
        let brine = json!({
            "op": "reveal_colored_hand_then_effect",
            "player": "$controller",
            "reveal": {
                "schema_version": 1,
                "color": "U",
                "result": {
                    "kind": "colored_hand_result_template",
                    "schema_version": 1,
                    "target_schema": { "categories": ["spell"], "count": 1, "source_exclusion": true, "zones": ["stack"] },
                    "effect": {
                        "op": "counter_unless_pay",
                        "schema_version": 2,
                        "player": "$target.current_controller.0",
                        "stack": "$target.0",
                        "cost": {
                            "W": 0, "U": 0, "B": 0, "R": 0, "G": 0, "C": 0,
                            "GENERIC": { "kind": "selected_hand_reveal_count", "coefficient": 1, "schema_version": 1 }
                        }
                    }
                }
            }
        });
        let ab_act = make_ab(
            "activate",
            "battlefield",
            &[CAP_REVEAL_COLORED_COUNT_RESULT, CAP_REVEAL_COLORED_COUNT_ACTIVATION],
        );
        ctx.current_ability = Some(&ab_act);
        let spell_target = TargetRequirement::StackSpell {
            exclude_self: true,
            predicate: None,
        };
        assert_eq!(
            lower_reveal_colored_hand_then_effect(
                &ctx,
                brine.as_object().unwrap(),
                &[spell_target],
                &mut derivatives,
             crate::test_support::test_treasure_token,)
            .unwrap(),
            Operation::RevealColoredHandThenEffect {
                color: Some(ManaColor::Blue),
                followup: ColoredHandFollowup::CounterUnlessPay {
                    target: 0,
                    generic_coefficient: 1,
                },
            }
        );

        // v2: Vault 21: House Gambit (emits canonical Treasure derivative)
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
        let ab_saga = make_ab(
            "saga.chapter.3",
            "battlefield",
            &[
                CAP_REVEAL_MATCHING_NONLAND_MV,
                CAP_TOKEN_FIXED_DEFINITION,
                CAP_MANA_ACTIVATED_FIXED_OUTPUT,
            ],
        );
        ctx.current_ability = Some(&ab_saga);
        let v2_op = lower_reveal_colored_hand_then_effect(&ctx, vault21.as_object().unwrap(), &[], &mut derivatives, crate::test_support::test_treasure_token)
        .unwrap();
        assert_eq!(derivatives.len(), 1);
        assert_eq!(derivatives[0].name, "Treasure Token");
        assert_eq!(derivatives[0].subtypes, vec!["treasure".to_string()]);
        assert_eq!(derivatives[0].abilities.len(), 1);
        assert_eq!(
            v2_op,
            Operation::RevealColoredHandThenEffect {
                color: None,
                followup: ColoredHandFollowup::MatchingManaValueTreasures {
                    maximum: 5,
                    treasure_token: derivatives[0].id.clone(),
                },
            }
        );

        // v3: Sarkhan, Dragon Ascendant (emits canonical Treasure derivative)
        let sarkhan = json!({
            "op": "reveal_colored_hand_then_effect",
            "player": "$controller",
            "reveal": {
                "schema_version": 3,
                "subtype": "dragon",
                "result": "treasure"
            }
        });
        let ab_etb = make_ab(
            "permanent.enter.self",
            "battlefield",
            &[
                CAP_REVEAL_OPTIONAL_BEHOLD_DRAGON,
                CAP_TOKEN_FIXED_DEFINITION,
                CAP_MANA_ACTIVATED_FIXED_OUTPUT,
            ],
        );
        ctx.current_ability = Some(&ab_etb);
        let mut s_derivatives = Vec::new();
        let v3_op = lower_reveal_colored_hand_then_effect(
            &ctx,
            sarkhan.as_object().unwrap(),
            &[],
            &mut s_derivatives,
         crate::test_support::test_treasure_token,)
        .unwrap();
        assert_eq!(s_derivatives.len(), 1);
        assert_eq!(s_derivatives[0].name, derivatives[0].name);
        assert_eq!(s_derivatives[0].subtypes, derivatives[0].subtypes);
        assert_eq!(
            v3_op,
            Operation::RevealColoredHandThenEffect {
                color: None,
                followup: ColoredHandFollowup::BeholdSubtypeTreasure {
                    subtype: "dragon".to_owned(),
                    treasure_token: s_derivatives[0].id.clone(),
                },
            }
        );

        // Missing activation capability fails closed.
        let activated = make_ab("activate", "battlefield", &[CAP_REVEAL_COLORED_COUNT_RESULT]);
        ctx.current_ability = Some(&activated);
        assert!(
            lower_reveal_colored_hand_then_effect(
                &ctx,
                brine.as_object().unwrap(),
                &[TargetRequirement::StackSpell { exclude_self: true, predicate: None }],
                &mut s_derivatives,
                crate::test_support::test_treasure_token,
            )
            .is_err()
        );
    }
}
