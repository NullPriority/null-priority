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
//!   - Hidden-info-safe runtime primitives already exist in `crate::game::effects::w9_hand_inspection`,
//!     but `Operation` still has no variant to invoke opponent-hand inspection/choice.
//! - `fixed_hand_inspection`: 71 hits across 70 cards (`blocked_native`: 70, `blocked_upstream`: 1; 10 sub-shapes):
//!   - 37 `("reveal", "discard", predicate=true, "$controller", "$target.0")`
//!   - 11 `("look", "observe", predicate=false, "$controller", "$target.0")`
//!   - 10 `("reveal", "exile", predicate=true, "$controller", "$target.0")`
//!   - 3 `("look", "exile", predicate=true, optional_owner_play_tax=true, "$controller", "$target.0")`
//!   - 2 `("reveal", "observe", predicate=false, "$controller", "$target.0")`
//!   - 2 `("reveal_selected_three", "discard", predicate=true, "$target.0", "$target.0")`
//!   - 2 `("reveal", "discard_all", predicate=true, "$controller", "$target.0")`
//!   - 2 `("look", "discard", predicate=true, "$controller", "$target.0")`
//!   - 1 `("look", "observe", predicate=false, "$controller", "$context.defending_player")` (`Port Inspector`, `defending_hand_observation_version: 1`)
//!   - 1 `("reveal", "discard", predicate=true, "$controller", "$target_group.clause_0.0")` (`Render Speechless`)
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

use crate::game::artifacts::TokenDefinition;
use crate::game::artifacts::action_targets::TargetRequirement;
use crate::game::artifacts::instruction::{LinkedReturnDestination, Operation};
use crate::game::state::ExileLinkLifetime;

use super::context::{LoweringContext, LoweringError, LoweringResult};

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

const INNER_EXILE_KEYS: &[&str] = &[
    "ability_pair",
    "controller",
    "mode",
    "quality",
    "target",
];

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

fn err(msg: impl Into<String>) -> LoweringError {
    LoweringError::native(msg)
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
        .ok_or_else(|| err(format!("{label} missing `etb_hand_exile_until_ltb_version`")))?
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
/// Always fails closed today because `crate::game::artifacts::instruction::Operation`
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
        OP_FIXED_HAND_INSPECTION => Err(err(
            "effect opcode `fixed_hand_inspection` (71 hits across 70 cards in wave 6 across 10 sub-shapes) \
             is not faithfully representable on existing Operation variants; requires \
             Operation::InspectHandAndAct { target: RecipientRef, visibility: HandVisibility, \
             chooser: RecipientRef, action: HandInspectionAction, predicate: Option<ObjectPredicate>, \
             optional_owner_play_tax: Option<ManaCost> } (including defending-player look/observe \
             and target_group.clause_0.0 bindings)",
        )),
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
        OP_LOOK_AT_HAND | OP_DISCARD_CHOSEN | OP_THOUGHTSEIZE | OP_DURESS
        | OP_CHOOSE_CARD_FROM_HAND | OP_EXILE_FROM_HAND => Err(err(format!(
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
    use crate::game::lowering::input::{AbilityIR, CardProgram, CardRecord, FaceIR};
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
        extra.as_object_mut().unwrap().insert("extra".into(), json!(true));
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
        assert_eq!(parsed.lifetime(), ExileLinkLifetime::ReturnOnSourceDeparture);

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
        assert!(err.message.contains("Operation::HandInspectionExileUntilLtb"));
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
        let err = run_lower(6, "creature.becomes_blocked", port_inspector, &[]).unwrap_err();
        assert!(err.message.contains("71 hits across 70 cards"));
        assert!(err.message.contains("10 sub-shapes"));
        assert!(err.message.contains("defending-player"));

        let render_speechless = json!({
            "op": OP_FIXED_HAND_INSPECTION,
            "action": "discard",
            "inspection": "reveal",
            "player": "$controller",
            "target": "$target_group.clause_0.0",
        });
        let err = run_lower(6, "resolve", render_speechless, &[]).unwrap_err();
        assert!(err.message.contains("target_group.clause_0.0"));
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
        let ctx = base.for_ability(&program.abilities[0]).unwrap().for_instruction(0);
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
