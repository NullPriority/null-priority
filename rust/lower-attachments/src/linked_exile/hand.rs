//! Linked-exile hand-inspection lowering helpers and closed validators
//! (`etb_hand_exile_until_ltb` and `etb_hand_exile_until_ltb_return`).
//!
//! Extracted verbatim from `w9_hand_inspection.rs`.

use np_card_program::OperationValidateExt;
use std::collections::BTreeSet;

use serde_json::{Map, Value};

use np_card_program::artifacts::action_targets::TargetRequirement;
use np_card_program::artifacts::instruction::{LinkedReturnDestination, Operation};
use np_card_program::artifacts::TokenDefinition;
use np_game_types::object::ExileLinkLifetime;

use np_lowering_input::context::{LoweringContext, LoweringResult, err};

pub const OP_ETB_HAND_EXILE_UNTIL_LTB: &str = "etb_hand_exile_until_ltb";
pub const OP_ETB_HAND_EXILE_UNTIL_LTB_RETURN: &str = "etb_hand_exile_until_ltb_return";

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
    pub(crate) mode: HandExileMode,
    pub(crate) quality: HandExileQuality,
    pub(crate) target_slot: u8,
}

impl ParsedEtbHandExileUntilLtb {
    pub fn lifetime(self) -> ExileLinkLifetime {
        self.mode.lifetime()
    }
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

pub fn req_str<'a>(map: &'a Map<String, Value>, key: &str, label: &str) -> LoweringResult<&'a str> {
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

/// Bind the exact hand quality and return lifetime to the inspected choice.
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
    use np_card_program::artifacts::instruction::{
        HandChooser, HandInspectionAction, HandInspectionTarget, HandVisibility,
    };
    use np_card_program::artifacts::{CardType, ObjectPredicate};
    use np_game_types::object::Zone;
    let ability = ctx.current_ability.ok_or_else(|| err("hand exile requires an entering source"))?;
    if ability.event != "permanent.enter.self" || ability.active_zone != "battlefield"
        || !ability.has_capability("choice.target_hand.fixed_inspection_move")
        || !ability.has_capability("zone.exile.linked_ability_pair")
        || !ability.has_capability("zone.exile_until_source_departure.fixed")
        || !ability.has_capability("target.revalidate_resolution")
    {
        return Err(err("hand exile requires an authenticated ETB inspection"));
    }
    let returns: Vec<_> = ctx.program.abilities.iter().filter(|sibling| {
        ctx.is_current_face(sibling) && sibling.effects.iter().any(|effect|
            effect.get("op").and_then(Value::as_str) == Some(OP_ETB_HAND_EXILE_UNTIL_LTB_RETURN))
    }).collect();
    match (parsed.mode, returns.as_slice()) {
        (HandExileMode::SingleDuration, []) => {}
        (HandExileMode::LinkedTwoTrigger, [sibling])
            if sibling.event == "permanent.leave.self" && sibling.active_zone == "battlefield"
                && sibling.effects.len() == 1 && parsed.quality == HandExileQuality::Nonland =>
        {
            let ret = sibling.effects[0].as_object().ok_or_else(|| err("missing paired return"))?;
            lower_etb_hand_exile_until_ltb_return(ctx, ret, &[], &mut Vec::new())?;
        }
        _ => return Err(err("hand exile lifetime differs from the paired return")),
    }
    let mut types_none = vec![CardType::Land];
    if parsed.quality == HandExileQuality::NoncreatureNonland {
        types_none.push(CardType::Creature);
    }
    let op = Operation::InspectHandAndAct {
        target: HandInspectionTarget::TargetSlot { slot: parsed.target_slot },
        visibility: HandVisibility::Reveal,
        chooser: HandChooser::Controller,
        action: HandInspectionAction::ExileLinked { lifetime: parsed.lifetime() },
        predicate: Some(ObjectPredicate {
            zones: vec![Zone::Hand], types_none, ..ObjectPredicate::default()
        }),
        optional_owner_play_tax: None,
    };
    op.validate().map_err(|e| err(e.to_string()))?;
    Ok(op)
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
        entry_counters: Vec::new(),
        transformed: false,
    })
}

// Unit tests live in `np-lowering` because they dispatch through
// `instructions::library_hand::inspection::lower_hand_inspection_opcode`.
