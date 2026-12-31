//! Wave 9 standalone hand-inspection lowering helpers and closed validators.
//!
//! Corpus mining summary across `np_project_v6_wave6/results.jsonl` (36,929 cards)
//! and `corpus_enriched_jsonl` (77 JSONL shards):
//! - `etb_hand_exile_until_ltb_return`: 8 hits — all 8 op nodes lower via
//!   `lower_etb_hand_exile_until_ltb_return` ->
//!   `Operation::ReturnLinkedExiled { destination: LinkedReturnDestination::Hand, .. }`
//!   (in `np_project_v6_wave6/results.jsonl` the cards remain `blocked_native`: 5 /
//!   `blocked_upstream`: 3 due to their other abilities such as `etb_hand_exile_until_ltb`
//!   or upstream/catalog blockers):
//!   - `Tidehollow Sculler`, `Mesmeric Fiend`, `Ashiok's Erasure`,
//!     `Champion of the Weird`, `Champion of the Clachan`,
//!     `Champions of the Perfect`, `Champion of the Path`,
//!     `Champions of the Shoal`
//! - `etb_hand_exile_until_ltb`: 4 hits (all `blocked_native`):
//!   - `Brain Maggot` (`single_duration`, `nonland`)
//!   - `Kitesail Freebooter` (`single_duration`, `noncreature_nonland`)
//!   - `Tidehollow Sculler` (`linked_two_trigger`, `nonland`)
//!   - `Mesmeric Fiend` (`linked_two_trigger`, `nonland`)
//!   - Hidden-info-safe runtime primitives already exist in `_np_rules_native::game::effects::w9_hand_inspection`,
//!     but `Operation` still has no variant to invoke opponent-hand inspection/choice.
//! - `fixed_hand_inspection`: 71 Phase 2 findings across 71 Commander-legal cards
//!   (**65 solo** / 6 multi-blocked) across 10 exact sub-shapes, plus 2 upstream/price-blocked
//!   corpus cards (`Null Summoner`, `Dread Fugue`) and 5 extra Commander-legal corpus cards
//!   (`Collective Brutality`, `The Cruelty of Gix`, `Visage of Dread // Dread Osseosaur`,
//!   `Invasion of Gobakhan // Lightshield Array`, `Pelakka Predation // Pelakka Caverns`)
//!   for **87 nodes across 78 cards** in `corpus_enriched_jsonl` (21 distinct predicate shapes
//!   including `null`):
//!   - 34/38 (`44` P2 nodes, `51` corpus nodes) `("reveal", "discard", predicate=true, "$controller", "$target.0")`
//!   - 11/12 (`13` P2 nodes, `13` corpus nodes) `("look", "observe", predicate=false, "$controller", "$target.0")` (incl. starter card `Peek` `873abbf4-c9b5-4b8f-8cd0-613cf3b9b1d5`)
//!   -  9/ 9 (` 9` P2 nodes, `10` corpus nodes) `("reveal", "exile", predicate=true, "$controller", "$target.0")`
//!   -  2/ 2 (` 2` P2 nodes, ` 3` corpus nodes) `("look", "exile", predicate=true, optional_owner_play_tax=2, "$controller", "$target.0")`
//!   -  2/ 2 (` 2` P2 nodes, ` 2` corpus nodes) `("reveal", "discard_all", predicate=true, "$controller", "$target.0")`
//!   -  2/ 2 (` 2` P2 nodes, ` 2` corpus nodes) `("reveal", "observe", predicate=false, "$controller", "$target.0")`
//!   -  2/ 2 (` 2` P2 nodes, ` 2` corpus nodes) `("reveal_selected_three", "discard", predicate=true, "$target.0", "$target.0")`
//!   -  1/ 2 (` 2` P2 nodes, ` 2` corpus nodes) `("look", "discard", predicate=true, "$controller", "$target.0")`
//!   -  1/ 1 (` 1` P2 node,  ` 1` corpus node ) `("look", "observe", predicate=false, "$controller", "$context.defending_player", defending_hand_observation_version=1)` (`Port Inspector`)
//!   -  1/ 1 (` 1` P2 node,  ` 1` corpus node ) `("reveal", "discard", predicate=true, "$controller", "$target_group.clause_0.0")` (`Render Speechless`)
//! - `reveal_hand_draw_per_match`: 2 hits (`Baleful Stare`, `Withering Gaze`; `blocked_native`)
//! - `reveal_random_hand_exile_cast`: 1 hit (`Planeswalker's Mischief`; `blocked_native`)
//! - `nightsnare_target_opponent`: 1 hit (`Nightsnare`; `blocked_native`)
//! - `reveal_hand`, `look_at_hand`, `discard_chosen`, `thoughtseize`, `duress`,
//!   `choose_card_from_hand`, `exile_from_hand`: 0 `effect_nodes` hits in wave 6.
//!   Land-entry `reveal_hand` is already handled separately by
//!   `lowering::entry::lower_entry_reveal_hand` (`zone.entry.reveal_hand_or_tapped`).
//!
//! Wave 7B/7Q audit: no additional opcode in `HAND_INSPECTION_OPCODES` is faithfully
//! representable on existing V6 `Operation` variants (`LinkedExileSetup` only supports
//! `Targets` / `SourceObject`, `HandSelection` only covers self/player-chosen hand
//! actions, `ApnapSelection` has no opponent-controller chooser / visibility / observe /
//! play-tax fields, and `DiscardHands` has no inspection or predicate filtering).
//!
//! This module is intentionally standalone and fails closed with exact minimal
//! artifact specifications for every shape not yet represented in `Operation`.

use std::collections::BTreeSet;

use serde_json::{Map, Value};

use _np_rules_native::game::artifacts::action_targets::TargetRequirement;
use _np_rules_native::game::artifacts::instruction::{
    HandChooser, HandInspectionAction as RuntimeHandInspectionAction, HandInspectionTarget,
    HandVisibility, LinkedReturnDestination, Operation,
};
use _np_rules_native::game::artifacts::object_predicate::ManaValueFilter;
use _np_rules_native::game::artifacts::{ManaColor, ManaCost, ObjectPredicate, TokenDefinition};
use _np_rules_native::game::state::{ExileLinkLifetime, Zone};

use super::context::{
    LoweringContext, LoweringResult, err, keyword_from_name, mana_color_from_symbol,
};
use super::w8_hand_inspection::{
    FixedHandCardPredicate, FixedHandInspectionSpec, HandInspectionAction,
    HandInspectionPlayerRef, HandInspectionVisibility, validate_fixed_hand_inspection,
};

pub const OP_ETB_HAND_EXILE_UNTIL_LTB: &str = "etb_hand_exile_until_ltb";
pub const OP_ETB_HAND_EXILE_UNTIL_LTB_RETURN: &str = "etb_hand_exile_until_ltb_return";
pub const OP_FIXED_HAND_INSPECTION: &str = "fixed_hand_inspection";
pub const OP_REVEAL_HAND_DRAW_PER_MATCH: &str = "reveal_hand_draw_per_match";
pub const OP_REVEAL_RANDOM_HAND_EXILE_CAST: &str = "reveal_random_hand_exile_cast";
pub const OP_NIGHTSNARE_TARGET_OPPONENT: &str = "nightsnare_target_opponent";
pub const OP_REVEAL_HAND: &str = "reveal_hand";
pub const OP_LOOK_AT_HAND: &str = "look_at_hand";
pub const OP_DISCARD_CHOSEN: &str = "discard_chosen";
pub const OP_THOUGHTSEIZE: &str = "thoughtseize";
pub const OP_DURESS: &str = "duress";
pub const OP_CHOOSE_CARD_FROM_HAND: &str = "choose_card_from_hand";
pub const OP_EXILE_FROM_HAND: &str = "exile_from_hand";

pub const HAND_INSPECTION_OPCODES: &[&str] = &[
    OP_ETB_HAND_EXILE_UNTIL_LTB,
    OP_ETB_HAND_EXILE_UNTIL_LTB_RETURN,
    OP_FIXED_HAND_INSPECTION,
    OP_REVEAL_HAND_DRAW_PER_MATCH,
    OP_REVEAL_RANDOM_HAND_EXILE_CAST,
    OP_NIGHTSNARE_TARGET_OPPONENT,
    OP_REVEAL_HAND,
    OP_LOOK_AT_HAND,
    OP_DISCARD_CHOSEN,
    OP_THOUGHTSEIZE,
    OP_DURESS,
    OP_CHOOSE_CARD_FROM_HAND,
    OP_EXILE_FROM_HAND,
];

const ABILITY_PAIR_SINGLE_DURATION: &str = "etb-hand-exile-until-ltb:single-duration";
const ABILITY_PAIR_LINKED_TWO_TRIGGER: &str = "etb-hand-exile-until-ltb:linked-two-trigger";

const OUTER_EXILE_KEYS: &[&str] = &[
    "op",
    "etb_hand_exile_until_ltb_version",
    "target",
    "etb_hand_exile_until_ltb",
];

const INNER_EXILE_KEYS: &[&str] = &["ability_pair", "controller", "mode", "quality", "target"];

const RETURN_KEYS: &[&str] = &[
    "op",
    "etb_hand_exile_until_ltb_version",
    "ability_pair",
    "controller",
];

/// Closed card-quality filter for `etb_hand_exile_until_ltb` observed in wave 5.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum HandExileQuality {
    /// Matches Brain Maggot, Tidehollow Sculler, Mesmeric Fiend ("nonland card").
    Nonland,
    /// Matches Kitesail Freebooter ("noncreature, nonland card").
    NoncreatureNonland,
}

impl HandExileQuality {
    pub fn as_str(self) -> &'static str {
        match self {
            Self::Nonland => "nonland",
            Self::NoncreatureNonland => "noncreature_nonland",
        }
    }
}

/// Closed lifetime/pairing mode for `etb_hand_exile_until_ltb` observed in wave 5.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum HandExileMode {
    /// CR 610.3 single-duration exile until source leaves the battlefield.
    SingleDuration,
    /// CR 607.2a linked two-trigger pair (exile on ETB, return on LTB).
    LinkedTwoTrigger,
}

impl HandExileMode {
    pub fn lifetime(self) -> ExileLinkLifetime {
        match self {
            Self::SingleDuration => ExileLinkLifetime::ReturnOnSourceDeparture,
            Self::LinkedTwoTrigger => ExileLinkLifetime::LinkedSourceEffect,
        }
    }

    pub fn ability_pair(self) -> &'static str {
        match self {
            Self::SingleDuration => ABILITY_PAIR_SINGLE_DURATION,
            Self::LinkedTwoTrigger => ABILITY_PAIR_LINKED_TWO_TRIGGER,
        }
    }
}

/// Validated lowering-side representation of an `etb_hand_exile_until_ltb` node.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct ParsedEtbHandExileUntilLtb {
    pub mode: HandExileMode,
    pub quality: HandExileQuality,
    pub target_slot: u8,
}

impl ParsedEtbHandExileUntilLtb {
    pub fn lifetime(self) -> ExileLinkLifetime {
        self.mode.lifetime()
    }
}

pub fn is_hand_inspection_opcode(op: &str) -> bool {
    HAND_INSPECTION_OPCODES.contains(&op)
}

fn require_exact_keys(
    map: &Map<String, Value>,
    expected: &[&str],
    label: &str,
) -> LoweringResult<()> {
    if map.len() == expected.len() && expected.iter().all(|k| map.contains_key(*k)) {
        Ok(())
    } else {
        Err(err(format!(
            "{label} has unexpected fields: got {:?}, expected {:?}",
            map.keys().collect::<BTreeSet<_>>(),
            expected
        )))
    }
}

fn req_str<'a>(map: &'a Map<String, Value>, key: &str, label: &str) -> LoweringResult<&'a str> {
    map.get(key)
        .ok_or_else(|| err(format!("{label} missing required field `{key}`")))?
        .as_str()
        .ok_or_else(|| err(format!("{label} field `{key}` must be a string")))
}

fn req_version_one(map: &Map<String, Value>, label: &str) -> LoweringResult<()> {
    let version = map
        .get("etb_hand_exile_until_ltb_version")
        .ok_or_else(|| {
            err(format!(
                "{label} missing `etb_hand_exile_until_ltb_version`"
            ))
        })?
        .as_u64()
        .ok_or_else(|| {
            err(format!(
                "{label} field `etb_hand_exile_until_ltb_version` must be an integer"
            ))
        })?;
    if version != 1 {
        return Err(err(format!(
            "{label} has unsupported `etb_hand_exile_until_ltb_version` {version} (expected 1)"
        )));
    }
    Ok(())
}

/// Strictly validate an `etb_hand_exile_until_ltb` node against the closed wave 5 schema.
pub fn validate_etb_hand_exile_until_ltb(
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
) -> LoweringResult<ParsedEtbHandExileUntilLtb> {
    require_exact_keys(map, OUTER_EXILE_KEYS, OP_ETB_HAND_EXILE_UNTIL_LTB)?;
    if req_str(map, "op", OP_ETB_HAND_EXILE_UNTIL_LTB)? != OP_ETB_HAND_EXILE_UNTIL_LTB {
        return Err(err("expected op `etb_hand_exile_until_ltb`"));
    }
    req_version_one(map, OP_ETB_HAND_EXILE_UNTIL_LTB)?;

    let outer_target = req_str(map, "target", OP_ETB_HAND_EXILE_UNTIL_LTB)?;
    if outer_target != "$target.0" {
        return Err(err(format!(
            "etb_hand_exile_until_ltb has unsupported target binding `{outer_target}` (expected `$target.0`)"
        )));
    }

    if targets.len() != 1 || targets[0] != TargetRequirement::OpponentPlayer {
        return Err(err(format!(
            "etb_hand_exile_until_ltb requires exactly one TargetRequirement::OpponentPlayer target, got {targets:?}"
        )));
    }

    let inner = map
        .get("etb_hand_exile_until_ltb")
        .and_then(Value::as_object)
        .ok_or_else(|| {
            err("etb_hand_exile_until_ltb field `etb_hand_exile_until_ltb` must be an object")
        })?;
    require_exact_keys(inner, INNER_EXILE_KEYS, "etb_hand_exile_until_ltb spec")?;

    let inner_target = req_str(inner, "target", "etb_hand_exile_until_ltb spec")?;
    if inner_target != "$target.0" {
        return Err(err(format!(
            "etb_hand_exile_until_ltb spec has unsupported target binding `{inner_target}` (expected `$target.0`)"
        )));
    }

    let controller = req_str(inner, "controller", "etb_hand_exile_until_ltb spec")?;
    if controller != "$controller" {
        return Err(err(format!(
            "etb_hand_exile_until_ltb spec has unsupported controller `{controller}` (expected `$controller`)"
        )));
    }

    let mode = match req_str(inner, "mode", "etb_hand_exile_until_ltb spec")? {
        "single_duration" => HandExileMode::SingleDuration,
        "linked_two_trigger" => HandExileMode::LinkedTwoTrigger,
        other => {
            return Err(err(format!(
                "etb_hand_exile_until_ltb spec has unsupported mode `{other}`"
            )));
        }
    };

    let ability_pair = req_str(inner, "ability_pair", "etb_hand_exile_until_ltb spec")?;
    if ability_pair != mode.ability_pair() {
        return Err(err(format!(
            "etb_hand_exile_until_ltb spec ability_pair `{ability_pair}` does not match mode `{}` (expected `{}`)",
            match mode {
                HandExileMode::SingleDuration => "single_duration",
                HandExileMode::LinkedTwoTrigger => "linked_two_trigger",
            },
            mode.ability_pair()
        )));
    }

    let quality = match req_str(inner, "quality", "etb_hand_exile_until_ltb spec")? {
        "nonland" => HandExileQuality::Nonland,
        "noncreature_nonland" => HandExileQuality::NoncreatureNonland,
        other => {
            return Err(err(format!(
                "etb_hand_exile_until_ltb spec has unsupported quality `{other}` (expected `nonland` or `noncreature_nonland`)"
            )));
        }
    };

    Ok(ParsedEtbHandExileUntilLtb {
        mode,
        quality,
        target_slot: 0,
    })
}

/// Validate and lower `etb_hand_exile_until_ltb`.
///
/// Always fails closed today because `_np_rules_native::game::artifacts::instruction::Operation`
/// does not yet have a variant that reveals a target opponent's hand, asks the
/// controller to choose one card matching `HandExileQuality`, and exiles it as a
/// linked object with the given `ExileLinkLifetime`.
pub fn lower_etb_hand_exile_until_ltb(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 6 {
        return Err(err("etb_hand_exile_until_ltb requires schema version 6+"));
    }
    let parsed = validate_etb_hand_exile_until_ltb(map, targets)?;
    Err(err(format!(
        "etb_hand_exile_until_ltb ({:?}, {:?}, target=${}) requires new artifact variant: \
         Operation::HandInspectionExileUntilLtb {{ target: u8, lifetime: ExileLinkLifetime, quality: HandExileQuality }} \
         (plus linked-exile runtime execution for hidden-zone opponent-hand choice -> exile)",
        parsed.mode, parsed.quality, parsed.target_slot
    )))
}

/// Lower `etb_hand_exile_until_ltb_return` directly into the existing closed
/// [`Operation::ReturnLinkedExiled`] artifact targeting the exiled card's owner's hand.
pub fn lower_etb_hand_exile_until_ltb_return(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 6 {
        return Err(err(
            "etb_hand_exile_until_ltb_return requires schema version 6+",
        ));
    }
    require_exact_keys(map, RETURN_KEYS, OP_ETB_HAND_EXILE_UNTIL_LTB_RETURN)?;
    if req_str(map, "op", OP_ETB_HAND_EXILE_UNTIL_LTB_RETURN)? != OP_ETB_HAND_EXILE_UNTIL_LTB_RETURN
    {
        return Err(err("expected op `etb_hand_exile_until_ltb_return`"));
    }
    req_version_one(map, OP_ETB_HAND_EXILE_UNTIL_LTB_RETURN)?;

    let ability_pair = req_str(map, "ability_pair", OP_ETB_HAND_EXILE_UNTIL_LTB_RETURN)?;
    if ability_pair != ABILITY_PAIR_LINKED_TWO_TRIGGER {
        return Err(err(format!(
            "etb_hand_exile_until_ltb_return has unsupported ability_pair `{ability_pair}` (expected `{ABILITY_PAIR_LINKED_TWO_TRIGGER}`)"
        )));
    }

    let controller = req_str(map, "controller", OP_ETB_HAND_EXILE_UNTIL_LTB_RETURN)?;
    if controller != "$controller" {
        return Err(err(format!(
            "etb_hand_exile_until_ltb_return has unsupported controller `{controller}` (expected `$controller`)"
        )));
    }

    if !targets.is_empty() {
        return Err(err(format!(
            "etb_hand_exile_until_ltb_return expects no targets, got {targets:?}"
        )));
    }

    Ok(Operation::ReturnLinkedExiled {
        lifetime: ExileLinkLifetime::LinkedSourceEffect,
        destination: LinkedReturnDestination::Hand,
        tapped: false,
        delayed_next_end_step: false,
    })
}

/// Closed enumeration of all 10 `fixed_hand_inspection` structural sub-shapes
/// observed across all 87 `corpus_enriched_jsonl` nodes (78 Commander-legal cards;
/// 65 solo / 71 total Phase 2 Commander-legal findings).
///
/// None of these 10 sub-shapes are faithfully representable on existing `Operation`
/// variants; all lower through the single cohesive `Operation::InspectHandAndAct`
/// engine request documented in `phase6_prep/engine_requests/w9_hand_inspection.md`.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum FixedHandInspectionSubshape {
    /// 34 solo / 38 P2 cards (44 P2 nodes, 51 corpus nodes): reveal target hand, controller chooses 1 matching card to discard.
    RevealDiscardTarget,
    /// 11 solo / 12 P2 cards (13 P2 nodes, 13 corpus nodes): controller privately looks at target hand (includes starter card `Peek`).
    LookObserveTarget,
    /// 9 solo / 9 P2 cards (9 P2 nodes, 10 corpus nodes; +`Null Summoner` upstream): reveal target hand, controller chooses 1 matching card to exile.
    RevealExileTarget,
    /// 2 solo / 2 P2 cards (2 P2 nodes, 3 corpus nodes; +`Invasion of Gobakhan`): look at target hand, exile 1 matching card with optional owner play tax.
    LookExileTargetPlayTax,
    /// 2 solo / 2 P2 cards (`Amnesia`, `Trapfinder's Trick`): reveal target hand, discard every matching card.
    RevealDiscardAllTarget,
    /// 2 solo / 2 P2 cards (`Thoughtcutter Agent`, `Search Warrant`): reveal target hand publicly with no card movement.
    RevealObserveTarget,
    /// 2 solo / 2 P2 cards (`Blackmail`, `Pulse of the Dross`): target chooses 3 cards to reveal publicly, then controller chooses 1 to discard.
    RevealSelectedThreeDiscardSelf,
    /// 1 solo / 2 P2 cards (`Thrull Surgeon`, `Seer's Vision`): controller privately looks at target hand and chooses 1 matching card to discard.
    LookDiscardTarget,
    /// 1 solo / 1 P2 card (`Port Inspector`): controller privately looks at `$context.defending_player`'s hand (`defending_hand_observation_version: 1`).
    LookObserveDefendingPlayer,
    /// 1 solo / 1 P2 card (`Render Speechless`): reveal `$target_group.clause_0.0`'s hand, controller chooses 1 matching card to discard.
    RevealDiscardTargetGroupClause,
}

impl FixedHandInspectionSubshape {
    pub const ALL: &[Self] = &[
        Self::RevealDiscardTarget,
        Self::LookObserveTarget,
        Self::RevealExileTarget,
        Self::LookExileTargetPlayTax,
        Self::RevealDiscardAllTarget,
        Self::RevealObserveTarget,
        Self::RevealSelectedThreeDiscardSelf,
        Self::LookDiscardTarget,
        Self::LookObserveDefendingPlayer,
        Self::RevealDiscardTargetGroupClause,
    ];

    pub const fn as_str(self) -> &'static str {
        match self {
            Self::RevealDiscardTarget => "reveal_discard_target",
            Self::LookObserveTarget => "look_observe_target",
            Self::RevealExileTarget => "reveal_exile_target",
            Self::LookExileTargetPlayTax => "look_exile_target_play_tax",
            Self::RevealDiscardAllTarget => "reveal_discard_all_target",
            Self::RevealObserveTarget => "reveal_observe_target",
            Self::RevealSelectedThreeDiscardSelf => "reveal_selected_three_discard_self",
            Self::LookDiscardTarget => "look_discard_target",
            Self::LookObserveDefendingPlayer => "look_observe_defending_player",
            Self::RevealDiscardTargetGroupClause => "reveal_discard_target_group_clause",
        }
    }

    /// `(phase2_solo_cards, phase2_total_cards)` unlocked by this sub-shape.
    pub const fn phase2_counts(self) -> (usize, usize) {
        match self {
            Self::RevealDiscardTarget => (34, 38),
            Self::LookObserveTarget => (11, 12),
            Self::RevealExileTarget => (9, 9),
            Self::LookExileTargetPlayTax => (2, 2),
            Self::RevealDiscardAllTarget => (2, 2),
            Self::RevealObserveTarget => (2, 2),
            Self::RevealSelectedThreeDiscardSelf => (2, 2),
            Self::LookDiscardTarget => (1, 2),
            Self::LookObserveDefendingPlayer => (1, 1),
            Self::RevealDiscardTargetGroupClause => (1, 1),
        }
    }

    /// `(corpus_nodes, corpus_cards)` observed across `corpus_enriched_jsonl` (totals: 87 nodes / 78 cards).
    pub const fn corpus_counts(self) -> (usize, usize) {
        match self {
            Self::RevealDiscardTarget => (51, 43),
            Self::LookObserveTarget => (13, 12),
            Self::RevealExileTarget => (10, 10),
            Self::LookExileTargetPlayTax => (3, 3),
            Self::RevealDiscardAllTarget => (2, 2),
            Self::RevealObserveTarget => (2, 2),
            Self::RevealSelectedThreeDiscardSelf => (2, 2),
            Self::LookDiscardTarget => (2, 2),
            Self::LookObserveDefendingPlayer => (1, 1),
            Self::RevealDiscardTargetGroupClause => (1, 1),
        }
    }

    /// Whether card identities are revealed publicly to all seats and spectators (CR 701.16a).
    pub const fn is_public_reveal(self) -> bool {
        matches!(
            self,
            Self::RevealDiscardTarget
                | Self::RevealExileTarget
                | Self::RevealDiscardAllTarget
                | Self::RevealObserveTarget
                | Self::RevealSelectedThreeDiscardSelf
                | Self::RevealDiscardTargetGroupClause
        )
    }

    /// Whether foreign seats must be rejected with `ErrorCode::ForeignPilot`
    /// before exposing identities, eligible candidates, or accepting replies.
    pub const fn requires_foreign_pilot_guard(self) -> bool {
        !self.is_public_reveal() || !matches!(self, Self::RevealObserveTarget)
    }

    /// Whether resolution requires two decision stages (target selects reveal subset, then controller picks).
    pub const fn is_two_stage(self) -> bool {
        matches!(self, Self::RevealSelectedThreeDiscardSelf)
    }

    /// Upper bound on cards revealed from hand (`Some(3)` for `Blackmail` / `Pulse of the Dross`).
    pub const fn reveal_card_limit(self) -> Option<u8> {
        match self {
            Self::RevealSelectedThreeDiscardSelf => Some(3),
            _ => None,
        }
    }

    /// Whether `$controller` acts directly without an initial target-chosen reveal stage.
    pub const fn uses_controller_chooser(self) -> bool {
        !self.is_two_stage()
    }
}

/// Strictly classify a validated [`FixedHandInspectionSpec`] into one of the
/// 10 exact corpus sub-shapes, failing closed on any unverified combination.
pub fn classify_fixed_hand_subshape(
    spec: &FixedHandInspectionSpec,
) -> LoweringResult<FixedHandInspectionSubshape> {
    use HandInspectionAction as A;
    use HandInspectionPlayerRef as P;
    use HandInspectionVisibility as V;

    match (
        spec.visibility,
        spec.action,
        spec.predicate.is_some(),
        spec.player,
        spec.target,
        spec.optional_owner_play_tax.is_some(),
        spec.defending_hand_observation_version,
    ) {
        (V::Reveal, A::Discard, true, P::Controller, P::TargetSlot { slot: 0 }, false, None) => {
            Ok(FixedHandInspectionSubshape::RevealDiscardTarget)
        }
        (V::Look, A::Observe, false, P::Controller, P::TargetSlot { slot: 0 }, false, None) => {
            Ok(FixedHandInspectionSubshape::LookObserveTarget)
        }
        (V::Reveal, A::Exile, true, P::Controller, P::TargetSlot { slot: 0 }, false, None) => {
            Ok(FixedHandInspectionSubshape::RevealExileTarget)
        }
        (V::Look, A::Exile, true, P::Controller, P::TargetSlot { slot: 0 }, true, None) => {
            Ok(FixedHandInspectionSubshape::LookExileTargetPlayTax)
        }
        (V::Reveal, A::DiscardAll, true, P::Controller, P::TargetSlot { slot: 0 }, false, None) => {
            Ok(FixedHandInspectionSubshape::RevealDiscardAllTarget)
        }
        (V::Reveal, A::Observe, false, P::Controller, P::TargetSlot { slot: 0 }, false, None) => {
            Ok(FixedHandInspectionSubshape::RevealObserveTarget)
        }
        (
            V::RevealSelectedThree,
            A::Discard,
            true,
            P::TargetSlot { slot: 0 },
            P::TargetSlot { slot: 0 },
            false,
            None,
        ) => Ok(FixedHandInspectionSubshape::RevealSelectedThreeDiscardSelf),
        (V::Look, A::Discard, true, P::Controller, P::TargetSlot { slot: 0 }, false, None) => {
            Ok(FixedHandInspectionSubshape::LookDiscardTarget)
        }
        (V::Look, A::Observe, false, P::Controller, P::DefendingPlayer, false, Some(1)) => {
            Ok(FixedHandInspectionSubshape::LookObserveDefendingPlayer)
        }
        (
            V::Reveal,
            A::Discard,
            true,
            P::Controller,
            P::TargetGroupClause { clause: 0, slot: 0 },
            false,
            None,
        ) => Ok(FixedHandInspectionSubshape::RevealDiscardTargetGroupClause),
        other => Err(err(format!(
            "fixed_hand_inspection combination is outside the 10 verified corpus sub-shapes: {other:?}"
        ))),
    }
}

fn convert_color_codes(raw: &[String], label: &str) -> LoweringResult<Vec<ManaColor>> {
    let mut out = Vec::with_capacity(raw.len());
    for code in raw {
        let color = mana_color_from_symbol(code)
            .ok_or_else(|| err(format!("{label} has unsupported color `{code}`")))?;
        if color == ManaColor::Colorless {
            return Err(err(format!(
                "{label} cannot use colorless color code `{code}`; use `colorless` boolean"
            )));
        }
        out.push(color);
    }
    Ok(out)
}

/// Losslessly convert a [`FixedHandCardPredicate`] into a validated runtime
/// [`ObjectPredicate`] scoped to `Zone::Hand`.
///
/// Covers all 21 distinct predicate shapes observed across the 87 corpus nodes
/// (including `subtypes_any`, `excluded_supertypes`, `colors_any`, `types_all`,
/// `mana_value_min`, and `mana_value_max`). Fails closed if both `mana_value_min`
/// and `mana_value_max` are present with `min != max` because `ManaValueFilter`
/// only represents `Equal`, `AtMost`, and `AtLeast`.
pub fn hand_predicate_to_object_predicate(
    predicate: &FixedHandCardPredicate,
) -> LoweringResult<ObjectPredicate> {
    let mana_value = match (predicate.mana_value_min, predicate.mana_value_max) {
        (None, None) => None,
        (Some(min), None) => Some(ManaValueFilter::AtLeast(min)),
        (None, Some(max)) => Some(ManaValueFilter::AtMost(max)),
        (Some(min), Some(max)) if min == max => Some(ManaValueFilter::Equal(min)),
        (Some(min), Some(max)) => {
            return Err(err(format!(
                "fixed_hand_inspection predicate range [{min}, {max}] requires a closed ManaValueFilter range variant"
            )));
        }
    };

    let mut keywords_all = Vec::with_capacity(predicate.keywords_all.len());
    for name in &predicate.keywords_all {
        let kw = keyword_from_name(name).ok_or_else(|| {
            err(format!(
                "fixed_hand_inspection predicate has unsupported keyword `{name}`"
            ))
        })?;
        keywords_all.push(kw);
    }

    let obj = ObjectPredicate {
        zones: vec![Zone::Hand],
        types_all: predicate.types_all.clone(),
        types_any: predicate.types_any.clone(),
        types_none: predicate.excluded_types.clone(),
        subtypes_all: predicate.subtypes_all.clone(),
        subtypes_any: predicate.subtypes_any.clone(),
        subtypes_none: predicate.excluded_subtypes.clone(),
        supertypes_all: predicate.supertypes_all.clone(),
        supertypes_none: predicate.excluded_supertypes.clone(),
        colors_all: convert_color_codes(&predicate.colors_all, "predicate.colors_all")?,
        colors_any: convert_color_codes(&predicate.colors_any, "predicate.colors_any")?,
        colorless: predicate.colorless,
        keywords_all,
        mana_value,
        ..ObjectPredicate::default()
    };
    obj.validate()
        .map_err(|e| err(format!("fixed_hand_inspection ObjectPredicate invalid: {e}")))?;
    Ok(obj)
}

/// Strictly validated lowering-side plan for one `fixed_hand_inspection` node,
/// ready to construct `Operation::InspectHandAndAct` once landed in `rules-runtime`.
#[derive(Clone, Debug, Eq, PartialEq)]
pub struct ParsedFixedHandInspection {
    pub subshape: FixedHandInspectionSubshape,
    pub spec: FixedHandInspectionSpec,
    pub object_predicate: Option<ObjectPredicate>,
    pub optional_owner_play_tax: Option<ManaCost>,
}

/// Strictly validate a `fixed_hand_inspection` node against the closed wave-8
/// schema, classify it into one of the 10 corpus sub-shapes, convert any
/// predicate into a validated [`ObjectPredicate`], and check any play-tax cost.
pub fn validate_fixed_hand_inspection_subshape(
    schema_version: u16,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
) -> LoweringResult<ParsedFixedHandInspection> {
    let spec = validate_fixed_hand_inspection(map, schema_version, targets)?;
    let subshape = classify_fixed_hand_subshape(&spec)?;
    let object_predicate = spec
        .predicate
        .as_ref()
        .map(hand_predicate_to_object_predicate)
        .transpose()?;
    let optional_owner_play_tax = spec
        .optional_owner_play_tax
        .map(|tax| {
            let generic = u16::try_from(tax).map_err(|_| {
                err(format!(
                    "fixed_hand_inspection optional_owner_play_tax {tax} exceeds u16::MAX"
                ))
            })?;
            Ok(ManaCost {
                generic,
                colored: [0; 6],
            })
        })
        .transpose()?;
    Ok(ParsedFixedHandInspection {
        subshape,
        spec,
        object_predicate,
        optional_owner_play_tax,
    })
}

/// Strictly validate and lower a `fixed_hand_inspection` node into
/// [`Operation::InspectHandAndAct`].
pub fn lower_fixed_hand_inspection(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
) -> LoweringResult<Operation> {
    let parsed = validate_fixed_hand_inspection_subshape(ctx.schema_version, map, targets)?;
    let target = match parsed.spec.target {
        HandInspectionPlayerRef::TargetSlot { slot } => {
            HandInspectionTarget::TargetSlot { slot }
        }
        HandInspectionPlayerRef::TargetGroupClause { clause, slot } => {
            HandInspectionTarget::TargetGroupClause {
                group: u16::from(clause),
                slot,
            }
        }
        HandInspectionPlayerRef::DefendingPlayer => HandInspectionTarget::DefendingPlayer,
        HandInspectionPlayerRef::Controller => {
            return Err(err(
                "fixed_hand_inspection target `$controller` is not supported",
            ));
        }
    };
    let visibility = match parsed.spec.visibility {
        HandInspectionVisibility::Reveal => HandVisibility::Reveal,
        HandInspectionVisibility::Look => HandVisibility::Look,
        HandInspectionVisibility::RevealSelectedThree => HandVisibility::RevealSelectedThree,
    };
    let chooser = if parsed.subshape.is_two_stage() {
        HandChooser::TargetSelectsRevealThenControllerChooses
    } else {
        HandChooser::Controller
    };
    let action = match parsed.spec.action {
        HandInspectionAction::Observe => RuntimeHandInspectionAction::Observe,
        HandInspectionAction::Discard => RuntimeHandInspectionAction::Discard,
        HandInspectionAction::DiscardAll => RuntimeHandInspectionAction::DiscardAll,
        HandInspectionAction::Exile => RuntimeHandInspectionAction::Exile,
    };
    let op = Operation::InspectHandAndAct {
        target,
        visibility,
        chooser,
        action,
        predicate: parsed.object_predicate,
        optional_owner_play_tax: parsed.optional_owner_play_tax,
    };
    op.validate()
        .map_err(|e| err(format!("fixed_hand_inspection produced invalid InspectHandAndAct: {e}")))?;
    Ok(op)
}

/// Fail-closed unified dispatcher for all 13 wave-6/wave-9 hand-inspection opcodes.
pub fn lower_hand_inspection_opcode(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    let op = req_str(map, "op", "hand inspection instruction")?;
    match op {
        OP_ETB_HAND_EXILE_UNTIL_LTB_RETURN => {
            lower_etb_hand_exile_until_ltb_return(ctx, map, targets, derivatives)
        }
        OP_ETB_HAND_EXILE_UNTIL_LTB => {
            lower_etb_hand_exile_until_ltb(ctx, map, targets, derivatives)
        }
        OP_FIXED_HAND_INSPECTION => lower_fixed_hand_inspection(ctx, map, targets),
        OP_REVEAL_HAND_DRAW_PER_MATCH => Err(err(
            "effect opcode `reveal_hand_draw_per_match` (2 hits in wave 6: Baleful Stare, Withering Gaze) \
             requires a new Operation variant that reveals a target player's hand and draws equal to \
             the count of cards matching a color or land subtype",
        )),
        OP_REVEAL_RANDOM_HAND_EXILE_CAST => Err(err(
            "effect opcode `reveal_random_hand_exile_cast` (1 hit in wave 6: Planeswalker's Mischief) \
             requires a new Operation variant for random hand reveal, exile, optional cast permission, \
             and delayed return to owner's hand at next end step",
        )),
        OP_NIGHTSNARE_TARGET_OPPONENT => Err(err(
            "effect opcode `nightsnare_target_opponent` (1 hit in wave 6: Nightsnare) \
             requires a new Operation variant for revealing an opponent's hand and either discarding a \
             chosen nonland card or forcing the opponent to discard two cards",
        )),
        OP_REVEAL_HAND => Err(err(
            "effect opcode `reveal_hand` has 0 effect_nodes hits in wave 6 \
             (land-entry reveal is handled by lowering::entry::lower_entry_reveal_hand); \
             spell/trigger reveal requires Operation::RevealHand { target: u8 }",
        )),
        OP_LOOK_AT_HAND
        | OP_DISCARD_CHOSEN
        | OP_THOUGHTSEIZE
        | OP_DURESS
        | OP_CHOOSE_CARD_FROM_HAND
        | OP_EXILE_FROM_HAND => Err(err(format!(
            "effect opcode `{op}` has 0 effect_nodes hits in wave 6; \
             requires new artifact variant Operation::InspectHandAndAct \
             {{ target: u8, visibility: HandVisibility, predicate: Option<ObjectPredicate>, \
             destination: Zone, life_loss: Option<u32> }}"
        ))),
        other => Err(err(format!("not a hand inspection opcode: `{other}`"))),
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::lowering::input::{AbilityIR, CardProgram, CardRecord, FaceIR};
    use serde_json::json;

    fn make_ctx(event: &str, effect: Value) -> (CardRecord, CardProgram) {
        let ability = AbilityIR {
            key: format!("card-1:{event}:front:n1"),
            ability_id: format!("card-1:{event}:front:n1"),
            face_id: Some("front".to_string()),
            event: event.to_string(),
            active_zone: "battlefield".to_string(),
            destination: None,
            trust_level: "trusted".to_string(),
            capability_dependencies: Vec::new(),
            coverage: vec!["generated_oracle_ir".to_string()],
            effects: vec![effect],
            provenance: json!({ "face_id": "front" }),
            ..Default::default()
        };
        let record = CardRecord {
            oracle_id: "card-1".to_string(),
            name: "Test Card".to_string(),
            layout: "normal".to_string(),
            type_line: "Creature".to_string(),
            mana_cost: Some("{1}{B}".to_string()),
            commander_legal: true,
            ..Default::default()
        };
        let program = CardProgram {
            oracle_id: "card-1".to_string(),
            oracle_source_hash: "0".repeat(64),
            rulings_source_hash: "0".repeat(64),
            fingerprint: "0".repeat(64),
            trust_level: "trusted".to_string(),
            faces: vec![FaceIR {
                face_id: "front".to_string(),
                type_line: record.type_line.clone(),
                ..Default::default()
            }],
            abilities: vec![ability],
            ..Default::default()
        };
        (record, program)
    }

    fn run_lower(
        schema_version: u16,
        event: &str,
        effect: Value,
        targets: &[TargetRequirement],
    ) -> LoweringResult<Operation> {
        let (record, program) = make_ctx(event, effect.clone());
        let base = LoweringContext::new(&record, &program, schema_version);
        let ctx = base
            .for_ability(&program.abilities[0])
            .unwrap()
            .for_instruction(0);
        let mut derivatives = Vec::new();
        lower_hand_inspection_opcode(&ctx, effect.as_object().unwrap(), targets, &mut derivatives)
    }

    fn exile_node(mode: &str, ability_pair: &str, quality: &str) -> Value {
        json!({
            "op": "etb_hand_exile_until_ltb",
            "etb_hand_exile_until_ltb_version": 1,
            "target": "$target.0",
            "etb_hand_exile_until_ltb": {
                "ability_pair": ability_pair,
                "controller": "$controller",
                "mode": mode,
                "quality": quality,
                "target": "$target.0",
            }
        })
    }

    fn return_node(ability_pair: &str, controller: &str, version: u64) -> Value {
        json!({
            "op": "etb_hand_exile_until_ltb_return",
            "etb_hand_exile_until_ltb_version": version,
            "ability_pair": ability_pair,
            "controller": controller,
        })
    }

    #[test]
    fn lowers_etb_hand_exile_until_ltb_return_to_existing_operation() {
        let op = run_lower(
            6,
            "permanent.leave.self",
            return_node(ABILITY_PAIR_LINKED_TWO_TRIGGER, "$controller", 1),
            &[],
        )
        .unwrap();
        assert_eq!(
            op,
            Operation::ReturnLinkedExiled {
                lifetime: ExileLinkLifetime::LinkedSourceEffect,
                destination: LinkedReturnDestination::Hand,
                tapped: false,
                delayed_next_end_step: false,
            }
        );
    }

    #[test]
    fn return_rejects_invalid_variants() {
        let bad_version = run_lower(
            6,
            "permanent.leave.self",
            return_node(ABILITY_PAIR_LINKED_TWO_TRIGGER, "$controller", 2),
            &[],
        );
        assert!(bad_version.is_err());

        let bad_pair = run_lower(
            6,
            "permanent.leave.self",
            return_node(ABILITY_PAIR_SINGLE_DURATION, "$controller", 1),
            &[],
        );
        assert!(bad_pair.is_err());

        let bad_controller = run_lower(
            6,
            "permanent.leave.self",
            return_node(ABILITY_PAIR_LINKED_TWO_TRIGGER, "$owner", 1),
            &[],
        );
        assert!(bad_controller.is_err());

        let with_target = run_lower(
            6,
            "permanent.leave.self",
            return_node(ABILITY_PAIR_LINKED_TWO_TRIGGER, "$controller", 1),
            &[TargetRequirement::OpponentPlayer],
        );
        assert!(with_target.is_err());

        let mut extra = return_node(ABILITY_PAIR_LINKED_TWO_TRIGGER, "$controller", 1);
        extra
            .as_object_mut()
            .unwrap()
            .insert("extra".into(), json!(true));
        assert!(run_lower(6, "permanent.leave.self", extra, &[]).is_err());
    }

    #[test]
    fn validates_all_four_wave5_etb_hand_exile_shapes() {
        let brain_maggot = exile_node("single_duration", ABILITY_PAIR_SINGLE_DURATION, "nonland");
        let parsed = validate_etb_hand_exile_until_ltb(
            brain_maggot.as_object().unwrap(),
            &[TargetRequirement::OpponentPlayer],
        )
        .unwrap();
        assert_eq!(parsed.mode, HandExileMode::SingleDuration);
        assert_eq!(parsed.quality, HandExileQuality::Nonland);
        assert_eq!(
            parsed.lifetime(),
            ExileLinkLifetime::ReturnOnSourceDeparture
        );

        let kitesail = exile_node(
            "single_duration",
            ABILITY_PAIR_SINGLE_DURATION,
            "noncreature_nonland",
        );
        let parsed = validate_etb_hand_exile_until_ltb(
            kitesail.as_object().unwrap(),
            &[TargetRequirement::OpponentPlayer],
        )
        .unwrap();
        assert_eq!(parsed.quality, HandExileQuality::NoncreatureNonland);

        let sculler = exile_node(
            "linked_two_trigger",
            ABILITY_PAIR_LINKED_TWO_TRIGGER,
            "nonland",
        );
        let parsed = validate_etb_hand_exile_until_ltb(
            sculler.as_object().unwrap(),
            &[TargetRequirement::OpponentPlayer],
        )
        .unwrap();
        assert_eq!(parsed.mode, HandExileMode::LinkedTwoTrigger);
        assert_eq!(parsed.lifetime(), ExileLinkLifetime::LinkedSourceEffect);

        let mesmeric_fiend = exile_node(
            "linked_two_trigger",
            ABILITY_PAIR_LINKED_TWO_TRIGGER,
            "nonland",
        );
        let parsed = validate_etb_hand_exile_until_ltb(
            mesmeric_fiend.as_object().unwrap(),
            &[TargetRequirement::OpponentPlayer],
        )
        .unwrap();
        assert_eq!(parsed.mode, HandExileMode::LinkedTwoTrigger);
        assert_eq!(parsed.quality, HandExileQuality::Nonland);
        assert_eq!(parsed.target_slot, 0);
        assert_eq!(parsed.lifetime(), ExileLinkLifetime::LinkedSourceEffect);
        assert_eq!(HandExileQuality::Nonland.as_str(), "nonland");
        assert_eq!(
            HandExileQuality::NoncreatureNonland.as_str(),
            "noncreature_nonland"
        );
    }

    #[test]
    fn rejects_schema_version_below_6() {
        let ret = run_lower(
            5,
            "permanent.leave.self",
            return_node(ABILITY_PAIR_LINKED_TWO_TRIGGER, "$controller", 1),
            &[],
        );
        assert!(ret.is_err());
        assert!(ret.unwrap_err().message.contains("schema version 6+"));

        let exile = run_lower(
            5,
            "permanent.enter.self",
            exile_node("single_duration", ABILITY_PAIR_SINGLE_DURATION, "nonland"),
            &[TargetRequirement::OpponentPlayer],
        );
        assert!(exile.is_err());
        assert!(exile.unwrap_err().message.contains("schema version 6+"));
    }

    #[test]
    fn lowers_return_linked_exiled_that_passes_artifact_validation() {
        let op = run_lower(
            6,
            "permanent.leave.self",
            return_node(ABILITY_PAIR_LINKED_TWO_TRIGGER, "$controller", 1),
            &[],
        )
        .unwrap();
        assert!(op.validate().is_ok());
    }

    #[test]
    fn etb_hand_exile_fails_closed_with_minimal_artifact_spec() {
        let err = run_lower(
            6,
            "permanent.enter.self",
            exile_node("single_duration", ABILITY_PAIR_SINGLE_DURATION, "nonland"),
            &[TargetRequirement::OpponentPlayer],
        )
        .unwrap_err();
        assert!(
            err.message
                .contains("Operation::HandInspectionExileUntilLtb")
        );
    }

    #[test]
    fn etb_hand_exile_rejects_mismatched_and_unknown_shapes() {
        let mismatched = exile_node(
            "single_duration",
            ABILITY_PAIR_LINKED_TWO_TRIGGER,
            "nonland",
        );
        assert!(
            validate_etb_hand_exile_until_ltb(
                mismatched.as_object().unwrap(),
                &[TargetRequirement::OpponentPlayer],
            )
            .is_err()
        );

        let bad_quality = exile_node("single_duration", ABILITY_PAIR_SINGLE_DURATION, "land");
        assert!(
            validate_etb_hand_exile_until_ltb(
                bad_quality.as_object().unwrap(),
                &[TargetRequirement::OpponentPlayer],
            )
            .is_err()
        );

        let valid = exile_node("single_duration", ABILITY_PAIR_SINGLE_DURATION, "nonland");
        assert!(
            validate_etb_hand_exile_until_ltb(
                valid.as_object().unwrap(),
                &[TargetRequirement::Player],
            )
            .is_err()
        );

        let mut bad_outer_target = valid.clone();
        bad_outer_target
            .as_object_mut()
            .unwrap()
            .insert("target".into(), json!("$target.1"));
        assert!(
            validate_etb_hand_exile_until_ltb(
                bad_outer_target.as_object().unwrap(),
                &[TargetRequirement::OpponentPlayer],
            )
            .is_err()
        );

        let mut bad_inner_controller = valid.clone();
        bad_inner_controller["etb_hand_exile_until_ltb"]
            .as_object_mut()
            .unwrap()
            .insert("controller".into(), json!("$owner"));
        assert!(
            validate_etb_hand_exile_until_ltb(
                bad_inner_controller.as_object().unwrap(),
                &[TargetRequirement::OpponentPlayer],
            )
            .is_err()
        );

        let mut bad_inner_target = valid.clone();
        bad_inner_target["etb_hand_exile_until_ltb"]
            .as_object_mut()
            .unwrap()
            .insert("target".into(), json!("$target.1"));
        assert!(
            validate_etb_hand_exile_until_ltb(
                bad_inner_target.as_object().unwrap(),
                &[TargetRequirement::OpponentPlayer],
            )
            .is_err()
        );

        let mut extra_inner = valid.clone();
        extra_inner["etb_hand_exile_until_ltb"]
            .as_object_mut()
            .unwrap()
            .insert("extra".into(), json!(1));
        assert!(
            validate_etb_hand_exile_until_ltb(
                extra_inner.as_object().unwrap(),
                &[TargetRequirement::OpponentPlayer],
            )
            .is_err()
        );
    }

    #[test]
    fn wave6_unrepresentable_opcodes_fail_closed() {
        for op in [
            OP_FIXED_HAND_INSPECTION,
            OP_REVEAL_HAND_DRAW_PER_MATCH,
            OP_REVEAL_RANDOM_HAND_EXILE_CAST,
            OP_NIGHTSNARE_TARGET_OPPONENT,
        ] {
            assert!(is_hand_inspection_opcode(op));
            let err = run_lower(6, "resolve", json!({ "op": op }), &[]).unwrap_err();
            assert!(!err.message.is_empty());
        }
    }

    #[test]
    fn wave7q_fixed_hand_inspection_defending_player_and_group_shapes_fail_closed() {
        let port_inspector = json!({
            "op": OP_FIXED_HAND_INSPECTION,
            "action": "observe",
            "inspection": "look",
            "player": "$controller",
            "predicate": null,
            "target": "$context.defending_player",
            "defending_hand_observation_version": 1,
        });
        let port_op = run_lower(6, "creature.becomes_blocked", port_inspector, &[])
            .expect("Port Inspector defending-player look/observe must lower");
        assert!(matches!(
            port_op,
            Operation::InspectHandAndAct {
                target: HandInspectionTarget::DefendingPlayer,
                visibility: HandVisibility::Look,
                chooser: HandChooser::Controller,
                action: RuntimeHandInspectionAction::Observe,
                predicate: None,
                optional_owner_play_tax: None,
            }
        ));
        assert!(port_op.validate().is_ok());

        let render_speechless = json!({
            "op": OP_FIXED_HAND_INSPECTION,
            "action": "discard",
            "inspection": "reveal",
            "player": "$controller",
            "target": "$target_group.clause_0.0",
        });
        assert!(run_lower(6, "resolve", render_speechless, &[]).is_err());
    }

    fn base_query() -> Map<String, Value> {
        let mut q = Map::new();
        for arr_key in [
            "colors_all",
            "colors_any",
            "excluded_types",
            "keywords_all",
            "subtypes_all",
            "supertypes_all",
            "types_all",
            "types_any",
        ] {
            q.insert(arr_key.into(), json!([]));
        }
        for null_key in [
            "controller",
            "exclude_ref",
            "known_to_actor",
            "owner",
            "tapped",
            "token",
        ] {
            q.insert(null_key.into(), Value::Null);
        }
        q.insert("include_phased_out".into(), json!(false));
        q.insert("zones".into(), json!(["hand"]));
        q
    }

    fn hand_predicate_json(
        excluded_supertypes: Value,
        mana_value_min: Option<u64>,
        mana_value_max: Option<u64>,
        query_overrides: &[(&str, Value)],
        extended: bool,
    ) -> Value {
        let mut q = base_query();
        if extended {
            q.insert("colorless".into(), Value::Null);
            q.insert("excluded_subtypes".into(), json!([]));
            q.insert("state_predicate".into(), Value::Null);
            q.insert("subtypes_any".into(), json!([]));
        }
        for (k, v) in query_overrides {
            q.insert((*k).into(), v.clone());
        }
        json!({
            "excluded_supertypes": excluded_supertypes,
            "mana_value_max": mana_value_max,
            "mana_value_min": mana_value_min,
            "query": q,
        })
    }

    #[test]
    fn validates_all_10_fixed_hand_inspection_subshapes_and_counts() {
        let nonland = hand_predicate_json(
            json!([]),
            None,
            None,
            &[("excluded_types", json!(["land"]))],
            false,
        );
        let unrestricted = hand_predicate_json(json!([]), None, None, &[], false);
        let trap_subtypes = hand_predicate_json(
            json!([]),
            None,
            None,
            &[("subtypes_any", json!(["trap"]))],
            true,
        );

        let opp = &[TargetRequirement::OpponentPlayer];
        let any_player = &[TargetRequirement::Player];
        let cases: Vec<(FixedHandInspectionSubshape, Value, &[TargetRequirement])> = vec![
            (
                FixedHandInspectionSubshape::RevealDiscardTarget,
                json!({
                    "op": OP_FIXED_HAND_INSPECTION,
                    "inspection": "reveal",
                    "action": "discard",
                    "player": "$controller",
                    "target": "$target.0",
                    "predicate": nonland.clone(),
                }),
                opp,
            ),
            (
                // Starter card Peek (873abbf4-c9b5-4b8f-8cd0-613cf3b9b1d5)
                FixedHandInspectionSubshape::LookObserveTarget,
                json!({
                    "op": OP_FIXED_HAND_INSPECTION,
                    "inspection": "look",
                    "action": "observe",
                    "player": "$controller",
                    "target": "$target.0",
                    "predicate": null,
                }),
                any_player,
            ),
            (
                FixedHandInspectionSubshape::RevealExileTarget,
                json!({
                    "op": OP_FIXED_HAND_INSPECTION,
                    "inspection": "reveal",
                    "action": "exile",
                    "player": "$controller",
                    "target": "$target.0",
                    "predicate": nonland.clone(),
                }),
                opp,
            ),
            (
                FixedHandInspectionSubshape::LookExileTargetPlayTax,
                json!({
                    "op": OP_FIXED_HAND_INSPECTION,
                    "inspection": "look",
                    "action": "exile",
                    "player": "$controller",
                    "target": "$target.0",
                    "predicate": nonland.clone(),
                    "optional_owner_play_tax": 2,
                }),
                opp,
            ),
            (
                FixedHandInspectionSubshape::RevealDiscardAllTarget,
                json!({
                    "op": OP_FIXED_HAND_INSPECTION,
                    "inspection": "reveal",
                    "action": "discard_all",
                    "player": "$controller",
                    "target": "$target.0",
                    "predicate": trap_subtypes,
                }),
                any_player,
            ),
            (
                FixedHandInspectionSubshape::RevealObserveTarget,
                json!({
                    "op": OP_FIXED_HAND_INSPECTION,
                    "inspection": "reveal",
                    "action": "observe",
                    "player": "$controller",
                    "target": "$target.0",
                    "predicate": null,
                }),
                any_player,
            ),
            (
                FixedHandInspectionSubshape::RevealSelectedThreeDiscardSelf,
                json!({
                    "op": OP_FIXED_HAND_INSPECTION,
                    "inspection": "reveal_selected_three",
                    "action": "discard",
                    "player": "$target.0",
                    "target": "$target.0",
                    "predicate": unrestricted,
                }),
                any_player,
            ),
            (
                FixedHandInspectionSubshape::LookDiscardTarget,
                json!({
                    "op": OP_FIXED_HAND_INSPECTION,
                    "inspection": "look",
                    "action": "discard",
                    "player": "$controller",
                    "target": "$target.0",
                    "predicate": nonland.clone(),
                }),
                any_player,
            ),
            (
                FixedHandInspectionSubshape::LookObserveDefendingPlayer,
                json!({
                    "op": OP_FIXED_HAND_INSPECTION,
                    "inspection": "look",
                    "action": "observe",
                    "player": "$controller",
                    "target": "$context.defending_player",
                    "predicate": null,
                    "defending_hand_observation_version": 1,
                }),
                &[],
            ),
            (
                FixedHandInspectionSubshape::RevealDiscardTargetGroupClause,
                json!({
                    "op": OP_FIXED_HAND_INSPECTION,
                    "inspection": "reveal",
                    "action": "discard",
                    "player": "$controller",
                    "target": "$target_group.clause_0.0",
                    "predicate": nonland,
                }),
                &[],
            ),
        ];

        assert_eq!(cases.len(), FixedHandInspectionSubshape::ALL.len());
        let mut total_solo = 0usize;
        let mut total_cards = 0usize;
        let mut seen = BTreeSet::new();
        for (expected, node, targets) in cases {
            let parsed =
                validate_fixed_hand_inspection_subshape(6, node.as_object().unwrap(), targets)
                    .expect("valid corpus sub-shape must parse");
            assert_eq!(parsed.subshape, expected);
            assert!(seen.insert(expected.as_str()));
            if let Some(pred) = &parsed.object_predicate {
                assert_eq!(pred.zones.as_slice(), &[Zone::Hand]);
                assert!(pred.validate().is_ok());
            }
            let (solo, total) = expected.phase2_counts();
            total_solo += solo;
            total_cards += total;

            let (record, program) = make_ctx("resolve", node.clone());
            let base = LoweringContext::new(&record, &program, 6);
            let ctx = base
                .for_ability(&program.abilities[0])
                .unwrap()
                .for_instruction(0);
            let op = lower_fixed_hand_inspection(&ctx, node.as_object().unwrap(), targets)
                .expect("sub-shape must lower to Operation::InspectHandAndAct");
            assert!(
                op.validate().is_ok(),
                "invalid InspectHandAndAct for {}",
                expected.as_str()
            );
            assert!(matches!(op, Operation::InspectHandAndAct { .. }));
        }
        assert_eq!(total_solo, 65);
        assert_eq!(total_cards, 71);
    }

    #[test]
    fn converts_all_observed_complex_hand_predicates_losslessly() {
        let complex_cases = vec![
            // Psychic Spear (extended query keys + subtypes_any)
            hand_predicate_json(
                json!([]),
                None,
                None,
                &[("subtypes_any", json!(["arcane", "spirit"]))],
                true,
            ),
            // Inquisition of Kozilek (mana_value_max + excluded_types)
            hand_predicate_json(
                json!([]),
                None,
                Some(3),
                &[("excluded_types", json!(["land"]))],
                false,
            ),
            // Appetite for Brains (mana_value_min)
            hand_predicate_json(json!([]), Some(4), None, &[], false),
            // Lifebane Zombie (colors_any + types_all)
            hand_predicate_json(
                json!([]),
                None,
                None,
                &[
                    ("colors_any", json!(["G", "W"])),
                    ("types_all", json!(["creature"])),
                ],
                false,
            ),
            // Lay Bare the Heart (excluded_supertypes + excluded_types)
            hand_predicate_json(
                json!(["legendary"]),
                None,
                None,
                &[("excluded_types", json!(["land"]))],
                false,
            ),
            // Encroach (excluded_supertypes: basic + types_all: land)
            hand_predicate_json(
                json!(["basic"]),
                None,
                None,
                &[("types_all", json!(["land"]))],
                false,
            ),
            // Combined excluded_types + types_any
            hand_predicate_json(
                json!([]),
                None,
                None,
                &[
                    ("excluded_types", json!(["land"])),
                    (
                        "types_any",
                        json!(["artifact", "battle", "creature", "enchantment", "planeswalker"]),
                    ),
                ],
                false,
            ),
        ];

        for raw in complex_cases {
            let pred = super::super::w8_hand_inspection::parse_hand_predicate(&raw).unwrap();
            let obj = hand_predicate_to_object_predicate(&pred).unwrap();
            assert_eq!(obj.zones.as_slice(), &[Zone::Hand]);
            assert!(obj.validate().is_ok());
        }

        // Strict fail-closed on unrepresentable mana_value range [min, max] with min != max.
        let range = hand_predicate_json(json!([]), Some(2), Some(4), &[], false);
        let parsed = super::super::w8_hand_inspection::parse_hand_predicate(&range).unwrap();
        assert!(hand_predicate_to_object_predicate(&parsed).is_err());

        // Equal min == max collapses losslessly to ManaValueFilter::Equal.
        let exact = hand_predicate_json(json!([]), Some(3), Some(3), &[], false);
        let parsed = super::super::w8_hand_inspection::parse_hand_predicate(&exact).unwrap();
        assert_eq!(
            hand_predicate_to_object_predicate(&parsed)
                .unwrap()
                .mana_value,
            Some(ManaValueFilter::Equal(3))
        );
    }

    #[test]
    fn verifies_all_21_corpus_predicate_shapes_and_privacy_metadata() {
        // 20 non-null distinct predicate shapes (plus `null` for `observe` sub-shapes = 21 total).
        let non_null_shapes = vec![
            hand_predicate_json(json!([]), None, None, &[], false),
            hand_predicate_json(json!([]), None, None, &[("excluded_types", json!(["land"]))], false),
            hand_predicate_json(
                json!([]),
                None,
                None,
                &[("excluded_types", json!(["creature", "land"]))],
                false,
            ),
            hand_predicate_json(
                json!([]),
                None,
                None,
                &[("excluded_types", json!(["creature"]))],
                false,
            ),
            hand_predicate_json(
                json!([]),
                None,
                None,
                &[("types_any", json!(["artifact", "creature"]))],
                false,
            ),
            hand_predicate_json(
                json!([]),
                None,
                None,
                &[("types_any", json!(["instant", "sorcery"]))],
                false,
            ),
            hand_predicate_json(
                json!([]),
                None,
                None,
                &[
                    (
                        "types_any",
                        json!(["artifact", "battle", "creature", "enchantment", "planeswalker"]),
                    ),
                    ("excluded_types", json!(["land"])),
                ],
                false,
            ),
            hand_predicate_json(
                json!([]),
                None,
                None,
                &[("types_any", json!(["creature", "planeswalker"]))],
                false,
            ),
            hand_predicate_json(
                json!([]),
                None,
                None,
                &[("types_any", json!(["artifact", "instant", "sorcery"]))],
                false,
            ),
            hand_predicate_json(json!([]), None, None, &[("types_all", json!(["creature"]))], false),
            hand_predicate_json(json!([]), None, None, &[("types_all", json!(["artifact"]))], false),
            hand_predicate_json(
                json!([]),
                None,
                None,
                &[
                    ("types_all", json!(["creature"])),
                    ("colors_any", json!(["G", "W"])),
                ],
                false,
            ),
            hand_predicate_json(
                json!(["basic"]),
                None,
                None,
                &[("types_all", json!(["land"]))],
                false,
            ),
            hand_predicate_json(
                json!(["legendary"]),
                None,
                None,
                &[("excluded_types", json!(["land"]))],
                false,
            ),
            hand_predicate_json(
                json!([]),
                None,
                None,
                &[("subtypes_any", json!(["arcane", "spirit"]))],
                true,
            ),
            hand_predicate_json(
                json!([]),
                None,
                None,
                &[("subtypes_any", json!(["trap"]))],
                true,
            ),
            hand_predicate_json(json!([]), Some(3), None, &[], false),
            hand_predicate_json(json!([]), Some(4), None, &[], false),
            hand_predicate_json(
                json!([]),
                None,
                Some(2),
                &[("excluded_types", json!(["land"]))],
                false,
            ),
            hand_predicate_json(
                json!([]),
                None,
                Some(3),
                &[("excluded_types", json!(["land"]))],
                false,
            ),
        ];
        assert_eq!(non_null_shapes.len(), 20);
        for raw in non_null_shapes {
            let pred = super::super::w8_hand_inspection::parse_hand_predicate(&raw).unwrap();
            let obj = hand_predicate_to_object_predicate(&pred).unwrap();
            assert_eq!(obj.zones.as_slice(), &[Zone::Hand]);
            assert!(obj.validate().is_ok());
        }

        // Colorless color code `"C"` fails closed in favor of the `colorless` boolean.
        let colorless_code =
            hand_predicate_json(json!([]), None, None, &[("colors_any", json!(["C"]))], false);
        let parsed = super::super::w8_hand_inspection::parse_hand_predicate(&colorless_code).unwrap();
        assert!(hand_predicate_to_object_predicate(&parsed).is_err());

        // Corpus counts sum to 87 nodes / 78 cards, and privacy flags match closed sub-shapes.
        let (mut corpus_nodes, mut corpus_cards) = (0usize, 0usize);
        for &subshape in FixedHandInspectionSubshape::ALL {
            let (nodes, cards) = subshape.corpus_counts();
            corpus_nodes += nodes;
            corpus_cards += cards;
            assert_eq!(subshape.is_two_stage(), subshape.reveal_card_limit() == Some(3));
            assert_eq!(subshape.uses_controller_chooser(), !subshape.is_two_stage());
            assert_eq!(
                subshape.requires_foreign_pilot_guard(),
                !subshape.is_public_reveal()
                    || subshape != FixedHandInspectionSubshape::RevealObserveTarget
            );
        }
        assert_eq!(corpus_nodes, 87);
        assert_eq!(corpus_cards, 78);

        // Strict boundary rejections on play tax, observation version, and cross-field pairs.
        let nonland = hand_predicate_json(
            json!([]),
            None,
            None,
            &[("excluded_types", json!(["land"]))],
            false,
        );
        let opp = &[TargetRequirement::OpponentPlayer];
        let any_player = &[TargetRequirement::Player];
        for bad_tax in [0u64, 70_000u64] {
            let node = json!({
                "op": OP_FIXED_HAND_INSPECTION,
                "inspection": "look",
                "action": "exile",
                "player": "$controller",
                "target": "$target.0",
                "predicate": nonland.clone(),
                "optional_owner_play_tax": bad_tax,
            });
            assert!(validate_fixed_hand_inspection_subshape(6, node.as_object().unwrap(), opp).is_err());
        }
        let bad_obs_ver = json!({
            "op": OP_FIXED_HAND_INSPECTION,
            "inspection": "look",
            "action": "observe",
            "player": "$controller",
            "target": "$context.defending_player",
            "predicate": null,
            "defending_hand_observation_version": 2,
        });
        assert!(validate_fixed_hand_inspection_subshape(6, bad_obs_ver.as_object().unwrap(), &[]).is_err());
        let bad_three_exile = json!({
            "op": OP_FIXED_HAND_INSPECTION,
            "inspection": "reveal_selected_three",
            "action": "exile",
            "player": "$target.0",
            "target": "$target.0",
            "predicate": nonland.clone(),
        });
        assert!(
            validate_fixed_hand_inspection_subshape(6, bad_three_exile.as_object().unwrap(), any_player)
                .is_err()
        );
        let bad_look_discard_all = json!({
            "op": OP_FIXED_HAND_INSPECTION,
            "inspection": "look",
            "action": "discard_all",
            "player": "$controller",
            "target": "$target.0",
            "predicate": nonland,
        });
        assert!(
            validate_fixed_hand_inspection_subshape(6, bad_look_discard_all.as_object().unwrap(), any_player)
                .is_err()
        );
    }

    #[test]
    fn direct_entrypoints_reject_mismatched_op_and_unknown_mode() {
        let wrong_return_op = json!({
            "op": OP_ETB_HAND_EXILE_UNTIL_LTB,
            "etb_hand_exile_until_ltb_version": 1,
            "ability_pair": ABILITY_PAIR_LINKED_TWO_TRIGGER,
            "controller": "$controller",
        });
        let (record, program) = make_ctx("permanent.leave.self", wrong_return_op.clone());
        let base = LoweringContext::new(&record, &program, 6);
        let ctx = base
            .for_ability(&program.abilities[0])
            .unwrap()
            .for_instruction(0);
        let mut derivatives = Vec::new();
        assert!(
            lower_etb_hand_exile_until_ltb_return(
                &ctx,
                wrong_return_op.as_object().unwrap(),
                &[],
                &mut derivatives,
            )
            .is_err()
        );

        let unknown_mode = exile_node("unsupported_mode", ABILITY_PAIR_SINGLE_DURATION, "nonland");
        assert!(
            validate_etb_hand_exile_until_ltb(
                unknown_mode.as_object().unwrap(),
                &[TargetRequirement::OpponentPlayer],
            )
            .is_err()
        );
    }

    #[test]
    fn zero_hit_opcodes_fail_closed() {
        for op in [
            OP_REVEAL_HAND,
            OP_LOOK_AT_HAND,
            OP_DISCARD_CHOSEN,
            OP_THOUGHTSEIZE,
            OP_DURESS,
            OP_CHOOSE_CARD_FROM_HAND,
            OP_EXILE_FROM_HAND,
        ] {
            assert!(is_hand_inspection_opcode(op));
            let err = run_lower(6, "resolve", json!({ "op": op }), &[]).unwrap_err();
            assert!(!err.message.is_empty());
        }
        assert!(!is_hand_inspection_opcode("draw"));
        assert!(run_lower(6, "resolve", json!({ "op": "draw" }), &[]).is_err());
        assert!(run_lower(6, "resolve", json!({}), &[]).is_err());
    }
}
