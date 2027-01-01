//! Linked-exile hand-inspection lowering helpers and closed validators
//! (`etb_hand_exile_until_ltb` and `etb_hand_exile_until_ltb_return`).
//!
//! Extracted verbatim from `w9_hand_inspection.rs`.

use std::collections::BTreeSet;

use serde_json::{Map, Value};

use _np_rules_native::game::artifacts::action_targets::TargetRequirement;
use _np_rules_native::game::artifacts::instruction::{LinkedReturnDestination, Operation};
use _np_rules_native::game::artifacts::TokenDefinition;
use _np_rules_native::game::state::ExileLinkLifetime;

use crate::lowering::context::{LoweringContext, LoweringResult, err};

pub(crate) const OP_ETB_HAND_EXILE_UNTIL_LTB: &str = "etb_hand_exile_until_ltb";
pub(crate) const OP_ETB_HAND_EXILE_UNTIL_LTB_RETURN: &str = "etb_hand_exile_until_ltb_return";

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
pub(crate) enum HandExileQuality {
    /// Matches Brain Maggot, Tidehollow Sculler, Mesmeric Fiend ("nonland card").
    Nonland,
    /// Matches Kitesail Freebooter ("noncreature, nonland card").
    NoncreatureNonland,
}

impl HandExileQuality {
    pub(crate) fn as_str(self) -> &'static str {
        match self {
            Self::Nonland => "nonland",
            Self::NoncreatureNonland => "noncreature_nonland",
        }
    }
}

/// Closed lifetime/pairing mode for `etb_hand_exile_until_ltb` observed in wave 5.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub(crate) enum HandExileMode {
    /// CR 610.3 single-duration exile until source leaves the battlefield.
    SingleDuration,
    /// CR 607.2a linked two-trigger pair (exile on ETB, return on LTB).
    LinkedTwoTrigger,
}

impl HandExileMode {
    pub(crate) fn lifetime(self) -> ExileLinkLifetime {
        match self {
            Self::SingleDuration => ExileLinkLifetime::ReturnOnSourceDeparture,
            Self::LinkedTwoTrigger => ExileLinkLifetime::LinkedSourceEffect,
        }
    }

    pub(crate) fn ability_pair(self) -> &'static str {
        match self {
            Self::SingleDuration => ABILITY_PAIR_SINGLE_DURATION,
            Self::LinkedTwoTrigger => ABILITY_PAIR_LINKED_TWO_TRIGGER,
        }
    }
}

/// Validated lowering-side representation of an `etb_hand_exile_until_ltb` node.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub(crate) struct ParsedEtbHandExileUntilLtb {
    pub(crate) mode: HandExileMode,
    pub(crate) quality: HandExileQuality,
    pub(crate) target_slot: u8,
}

impl ParsedEtbHandExileUntilLtb {
    pub(crate) fn lifetime(self) -> ExileLinkLifetime {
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

pub(crate) fn req_str<'a>(map: &'a Map<String, Value>, key: &str, label: &str) -> LoweringResult<&'a str> {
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
pub(crate) fn validate_etb_hand_exile_until_ltb(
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
pub(crate) fn lower_etb_hand_exile_until_ltb(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 6 {
        return Err(err("etb_hand_exile_until_ltb requires schema version 6+"));
    }
    let parsed = validate_etb_hand_exile_until_ltb(map, targets)?;
    use _np_rules_native::game::artifacts::instruction::{
        HandChooser, HandInspectionAction, HandInspectionTarget, HandVisibility,
    };
    use _np_rules_native::game::artifacts::{CardType, ObjectPredicate};
    use _np_rules_native::game::state::Zone;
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
pub(crate) fn lower_etb_hand_exile_until_ltb_return(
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

#[cfg(test)]
mod tests {
    use super::*;
    use crate::lowering::input::{AbilityIR, CardProgram, CardRecord, FaceIR};
    use crate::lowering::instructions::library_hand::inspection::lower_hand_inspection_opcode;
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
                entry_counters: Vec::new(),
                transformed: false,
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
    fn hand_exile_requires_verified_lifetime_and_opponent() {
        let raw = exile_node("single_duration", ABILITY_PAIR_SINGLE_DURATION, "nonland");
        let (record, mut program) = make_ctx("permanent.enter.self", raw.clone());
        let lower = |program: &CardProgram, targets: &[TargetRequirement]| {
            let ctx = LoweringContext::new(&record, program, 6).for_ability(&program.abilities[0]).unwrap();
            lower_etb_hand_exile_until_ltb(&ctx, raw.as_object().unwrap(), targets, &mut vec![])
        };
        assert!(lower(&program, &[TargetRequirement::OpponentPlayer]).is_err());
        program.abilities[0].capability_dependencies = vec![
            "choice.target_hand.fixed_inspection_move".into(), "zone.exile.linked_ability_pair".into(),
            "zone.exile_until_source_departure.fixed".into(), "target.revalidate_resolution".into(),
        ];
        let operation = lower(&program, &[TargetRequirement::OpponentPlayer]).unwrap();
        assert_eq!(serde_json::from_slice::<Operation>(&serde_json::to_vec(&operation).unwrap()).unwrap(), operation);
        assert!(lower(&program, &[TargetRequirement::Player]).is_err());
        let mut sibling = program.abilities[0].clone();
        sibling.event = "permanent.leave.self".into();
        sibling.effects = vec![return_node(ABILITY_PAIR_LINKED_TWO_TRIGGER, "$controller", 1)];
        program.abilities.push(sibling);
        assert!(lower(&program, &[TargetRequirement::OpponentPlayer]).is_err());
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
}
