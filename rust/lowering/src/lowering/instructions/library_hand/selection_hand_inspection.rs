#![allow(dead_code)]

use std::collections::BTreeSet;

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

use _np_rules_native::game::artifacts::TokenDefinition;
use _np_rules_native::game::artifacts::action_targets::TargetRequirement;
use _np_rules_native::game::artifacts::instruction::Operation;

use crate::lowering::context::{
    LoweringContext, LoweringResult, err, exact_bool, exact_keys as has_exact_keys, exact_str,
    exact_u32,
};
use crate::lowering::instructions::library_hand::inspection_hand_inspection::parse_color_code;
// ---------------------------------------------------------------------------
// Wave 5 survey hits #22 / #23 / #25 (36 commander-legal cards / 37 corpus nodes)
// Strict schema-v6-gated validators & exact minimal AST gap diagnostics.
// None of these 3 families are faithfully representable on existing Operation
// variants today; all fail closed with exact minimal AST specifications.
// ---------------------------------------------------------------------------

pub(crate) const OP_INSPECT_TARGET_LIBRARY: &str = "inspect_target_library";
pub(crate) const CAP_INSPECT_TARGET_LIBRARY: &str = "library.inspect.fixed_target_player";
pub(crate) const CAP_REVALIDATE_RESOLUTION: &str = "target.revalidate_resolution";
pub(crate) const CAP_DESTINATION_REPLACEMENT: &str = "zone.change.destination_replacement";
pub(crate) const OP_HAND_LIBRARY_REDRAW: &str = "hand_library_redraw";
pub(crate) const OP_REVEAL_COLORED_HAND_THEN_EFFECT: &str = "reveal_colored_hand_then_effect";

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
pub(crate) enum TargetLibraryInspectionMode {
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
    pub(crate) const fn as_str(self) -> &'static str {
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
pub(crate) struct InspectTargetLibrarySpec {
    pub(crate) count: u16,
    pub(crate) mode: TargetLibraryInspectionMode,
    pub(crate) opponent_only: bool,
    pub(crate) target_slot: u8,
}

impl InspectTargetLibrarySpec {
    /// Returns the closed capability set required by this inspection mode.
    pub(crate) const fn required_capabilities(&self) -> &'static [&'static str] {
        match self.mode {
            TargetLibraryInspectionMode::Look => INSPECT_TARGET_LIBRARY_CAPABILITIES_LOOK,
            TargetLibraryInspectionMode::MayGraveyard
            | TargetLibraryInspectionMode::OneGraveyard
            | TargetLibraryInspectionMode::OneExile => INSPECT_TARGET_LIBRARY_CAPABILITIES_MOVE,
        }
    }

    /// Validates the closed `TargetLibraryInspectionSpec` invariants shared by
    /// lowering and future artifact construction.
    pub(crate) fn validate_invariants(&self) -> LoweringResult<()> {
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
    pub(crate) fn missing_operation_diagnostic(&self) -> String {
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
pub(crate) fn validate_inspect_target_library(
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
pub(crate) fn lower_inspect_target_library(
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
            _np_rules_native::game::artifacts::instruction::TargetLibraryInspectionMode::Look
        }
        TargetLibraryInspectionMode::MayGraveyard => {
            _np_rules_native::game::artifacts::instruction::TargetLibraryInspectionMode::MayGraveyard
        }
        TargetLibraryInspectionMode::OneGraveyard => {
            _np_rules_native::game::artifacts::instruction::TargetLibraryInspectionMode::OneGraveyard
        }
        TargetLibraryInspectionMode::OneExile => {
            _np_rules_native::game::artifacts::instruction::TargetLibraryInspectionMode::OneExile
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
pub(crate) enum HandLibraryRedrawScope {
    Controller,
    AllPlayers,
    EventPlayer,
}

/// Closed card selection mode for `hand_library_redraw`.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub(crate) enum HandLibraryRedrawSelection {
    All,
    Any,
}

/// Closed library placement mode for `hand_library_redraw`.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub(crate) enum HandLibraryRedrawPlacement {
    Shuffle,
    Bottom,
}

/// Strict typed specification for `hand_library_redraw` (13 corpus nodes / 11 cards).
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct HandLibraryRedrawSpec {
    pub(crate) scope: HandLibraryRedrawScope,
    pub(crate) selection: HandLibraryRedrawSelection,
    pub(crate) placement: HandLibraryRedrawPlacement,
    pub(crate) draw_offset: u8,
}

impl HandLibraryRedrawSpec {
    /// Returns the exact minimal `Operation` AST gap diagnostic.
    pub(crate) fn missing_operation_diagnostic(&self) -> String {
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
pub(crate) fn validate_hand_library_redraw(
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
pub(crate) enum RevealColoredHandSpec {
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
    pub(crate) fn missing_operation_diagnostic(&self) -> String {
        format!(
            "reveal_colored_hand_then_effect ({self:?}) requires new artifact variant \
             Operation::RevealFromHandThenEffect (self-hand reveal of matching cards feeding \
             selected_hand_reveal_count or matching-MV/subtype Treasure follow-up)"
        )
    }
}

/// Strictly validate a `reveal_colored_hand_then_effect` node with schema-v6 gating.
pub(crate) fn validate_reveal_colored_hand_then_effect(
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
        use crate::lowering::input::{AbilityIR, CardProgram, CardRecord};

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
                _np_rules_native::game::artifacts::instruction::TargetLibraryInspectionMode::Look,
                false,
            ),
            (
                "activate",
                "battlefield",
                &exile_node,
                vec![TargetRequirement::OpponentPlayer],
                &move_caps[..],
                2u16,
                _np_rules_native::game::artifacts::instruction::TargetLibraryInspectionMode::OneExile,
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
}
