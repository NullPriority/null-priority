//! Lowerer for the native `give_control` effect instruction (Wave 7 / schema-v6).
//!
//! Lowers closed Layer 2 permanent control transfers into [`Operation::GiveControl`],
//! reusing `rules-runtime`'s `ControlEffect` journal (CR 613.1b, CR 613.7,
//! CR 506.4 combat removal, CR 800.4a departure release, CR 800.4b in-game checks).
//!
//! Admitted corpus shapes:
//! - **schema_version 1** (18/19 nodes; Donate, Harmless Offering, Wrong Turn,
//!   Bazaar Trader, Humble Defector, Jinxed Ring, Jinxed Idol, Goblin Cadets,
//!   Witch Engine, Avarice Amulet, Sleeper Agent, Measure of Wickedness,
//!   Zedruu the Greathearted, Treacherous Pit-Dweller, Fruitcake Elemental,
//!   Mindslaver Toolkit, There // They're // Their, Witch Hunt):
//!   `card`: `"$target.<slot>"` or `"$source.zone_object"`,
//!   `controller`: `"$target.<slot>"` (announced player/opponent target),
//!   `source`: `"$source"`.
//! - **schema_version 2** (Starke of Rath):
//!   `card`: `"$source.zone_object"`,
//!   `controller`: `{"kind": "target_controller_information", "index": <slot>, "schema_version": 1}`,
//!   `source`: `"$source"`.
//!
//! - **schema_version 3**: source transfer at controller upkeep, using
//!   the same unique player metric as the intervening condition.
//!
//! Deferred shapes fail closed with explicit diagnostics:
//! - `schema_version: 4` (`damage_dealer_controller_information`: Contested War Zone)
//! - `schema_version: 5` (`source_control_reflexive`: Yes Man, Personal Securitron)
//! - `"$context.attacking_player"` (Coveted Jewel)

use serde_json::{Map, Value};

use _np_rules_native::game::artifacts::action_targets::TargetRequirement;
use _np_rules_native::game::artifacts::instruction::{ControlTarget, Operation};
use _np_rules_native::game::artifacts::{RecipientRef, TokenDefinition};
use _np_rules_native::game::layers::Duration;

use crate::lowering::context::{LoweringContext, LoweringResult, err, str_field};
use crate::lowering::gain_control::transfer::require_allowed_keys;

const ALLOWED_KEYS: &[&str] = &[
    "op",
    "card",
    "controller",
    "schema_version",
    "source",
    "source_control_reflexive",
];

fn parse_target_slot_ref(raw: &str, field: &str) -> LoweringResult<u8> {
    let rest = raw.strip_prefix("$target.").ok_or_else(|| {
        err(format!(
            "give_control `{field}` must be `$target.<slot>`, got `{raw}`"
        ))
    })?;
    rest.parse::<u8>().map_err(|_| {
        err(format!(
            "give_control `{field}` has invalid target slot `{raw}`"
        ))
    })
}

fn is_player_requirement(req: &TargetRequirement) -> bool {
    matches!(
        req,
        TargetRequirement::Player | TargetRequirement::OpponentPlayer
    )
}

fn is_permanent_requirement(req: &TargetRequirement) -> bool {
    match req {
        TargetRequirement::Creature
        | TargetRequirement::CreatureOrPlaneswalker
        | TargetRequirement::Planeswalker
        | TargetRequirement::Battle => true,
        TargetRequirement::Object { predicate } => {
            predicate.zones == [_np_rules_native::game::state::Zone::Battlefield]
        }
        TargetRequirement::ObjectAlternatives { predicates } => {
            !predicates.is_empty()
                && predicates
                    .iter()
                    .all(|p| p.zones == [_np_rules_native::game::state::Zone::Battlefield])
        }
        _ => false,
    }
}

fn parse_control_target(
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
) -> LoweringResult<ControlTarget> {
    let raw = map
        .get("card")
        .and_then(Value::as_str)
        .ok_or_else(|| err("give_control missing required string field `card`"))?;
    if raw == "$source.zone_object" {
        return Ok(ControlTarget::Source);
    }
    let slot = parse_target_slot_ref(raw, "card")?;
    let req = targets.get(usize::from(slot)).ok_or_else(|| {
        err(format!(
            "give_control `card` target slot {slot} exceeds declared target count {}",
            targets.len()
        ))
    })?;
    if !is_permanent_requirement(req) {
        return Err(err(format!(
            "give_control `card` target slot {slot} must be a battlefield permanent target"
        )));
    }
    Ok(ControlTarget::Target { slot })
}

fn parse_recipient(
    map: &Map<String, Value>,
    schema_version: u64,
    targets: &[TargetRequirement],
) -> LoweringResult<RecipientRef> {
    let raw = map
        .get("controller")
        .ok_or_else(|| err("give_control missing required field `controller`"))?;

    match raw {
        Value::String(s) => {
            if s == "$context.attacking_player" {
                return Err(err(
                    "give_control `controller: \"$context.attacking_player\"` is deferred (requires attacking-player context binding)",
                ));
            }
            let slot = parse_target_slot_ref(s, "controller")?;
            let req = targets.get(usize::from(slot)).ok_or_else(|| {
                err(format!(
                    "give_control `controller` target slot {slot} exceeds declared target count {}",
                    targets.len()
                ))
            })?;
            if !is_player_requirement(req) {
                return Err(err(format!(
                    "give_control `controller` target slot {slot} must be a player or opponent target"
                )));
            }
            Ok(RecipientRef::AnnouncedTarget { slot })
        }
        Value::Object(obj) => {
            let kind = obj.get("kind").and_then(Value::as_str).unwrap_or("");
            match (schema_version, kind) {
                (2, "target_controller_information") => {
                    require_allowed_keys(
                        obj,
                        &["kind", "index", "schema_version"],
                        "give_control.controller",
                    )?;
                    if obj.get("schema_version").and_then(Value::as_u64) != Some(1) {
                        return Err(err(
                            "give_control target_controller_information requires schema_version 1",
                        ));
                    }
                    let index = obj
                        .get("index")
                        .and_then(Value::as_u64)
                        .ok_or_else(|| {
                            err("give_control target_controller_information missing integer `index`")
                        })?;
                    let slot = u8::try_from(index).map_err(|_| {
                        err("give_control target_controller_information `index` out of range")
                    })?;
                    let req = targets.get(usize::from(slot)).ok_or_else(|| {
                        err(format!(
                            "give_control target_controller_information slot {slot} exceeds declared target count {}",
                            targets.len()
                        ))
                    })?;
                    if !is_permanent_requirement(req) {
                        return Err(err(format!(
                            "give_control target_controller_information slot {slot} must be a battlefield permanent target"
                        )));
                    }
                    Ok(RecipientRef::TargetController { slot })
                }
                (_, "unique_player_maximum") => Err(err(
                    "give_control unique_player_maximum requires a guarded source transfer",
                )),
                (_, "damage_dealer_controller_information") => Err(err(
                    "give_control `damage_dealer_controller_information` controller selector is deferred (requires damage-dealer controller context)",
                )),
                (_, other) => Err(err(format!(
                    "give_control unsupported `controller` selector kind `{other}`"
                ))),
            }
        }
        _ => Err(err(
            "give_control field `controller` must be a string or selector object",
        )),
    }
}

fn unique_upkeep_recipient(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
) -> LoweringResult<RecipientRef> {
    use _np_rules_native::game::artifacts::quantity::{PlayerMaximumMetric, is_valid_player_maximum_subtype};
    use serde_json::json;
    let bad = || err("unique_player_maximum requires a matching controller upkeep condition");
    let ability = ctx.current_ability.ok_or_else(bad)?;
    let selector = map.get("controller").and_then(Value::as_object).ok_or_else(bad)?;
    let name = str_field(selector, "metric").ok_or_else(bad)?;
    if ability.event != "step.begin" || ability.active_zone != "battlefield"
        || !ability.has_capability("condition.player.unique_maximum")
        || !ability.has_coverage("intervening_condition")
        || !matches!(ability.effects.as_slice(), [node] if node.as_object() == Some(map))
        || map.get("controller") != Some(&json!({
            "kind":"unique_player_maximum", "metric":name, "schema_version":1
        }))
        || ability.event_condition.as_ref() != Some(&json!({"all":[
            {"all":[
                {"field":"player","op":"eq","value":"$source.controller"},
                {"field":"step","op":"eq","value":"upkeep"}
            ]},
            {"field":"fixed_public_state_condition","op":"truthy","value":true,"condition":{
                "amount":1,"counter_name":null,"fact":"unique_player_maximum","fact_parameter":name,
                "kind":"public_fact_at_least","predicate":null,"quantity":null,"schema_version":4
            }}
        ]}))
    {
        return Err(bad());
    }
    let metric = match name {
        "life" => PlayerMaximumMetric::Life,
        "hand_count" => PlayerMaximumMetric::HandCount,
        "creature_count" => PlayerMaximumMetric::CreatureCount,
        other => {
            let subtype = other.strip_prefix("subtype:").filter(|s| is_valid_player_maximum_subtype(s))
                .ok_or_else(bad)?;
            PlayerMaximumMetric::Subtype { subtype: subtype.to_owned() }
        }
    };
    Ok(RecipientRef::UniquePlayerMaximum { metric })
}

/// Lower a `give_control` effect JSON node into [`Operation::GiveControl`].
pub(crate) fn lower_give_control(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 6 {
        return Err(err("give_control requires schema-v6"));
    }
    if str_field(map, "op") != Some("give_control") {
        return Err(err("expected `give_control` opcode"));
    }
    require_allowed_keys(map, ALLOWED_KEYS, "give_control")?;

    if map.contains_key("source_control_reflexive") {
        return Err(err(
            "give_control `source_control_reflexive` is deferred (requires reflexive follow-up lowering)",
        ));
    }

    let source = str_field(map, "source")
        .ok_or_else(|| err("give_control missing required string field `source`"))?;
    if source != "$source" {
        return Err(err(format!(
            "give_control `source` must be \"$source\", got `{source}`"
        )));
    }

    let node_schema = map
        .get("schema_version")
        .and_then(Value::as_u64)
        .ok_or_else(|| err("give_control missing integer field `schema_version`"))?;
    if !matches!(node_schema, 1 | 2 | 3 | 4) {
        return Err(err(format!(
            "give_control unsupported schema_version `{node_schema}`"
        )));
    }

    let target = parse_control_target(map, targets)?;
    let recipient = if node_schema == 3 {
        if target != ControlTarget::Source || !targets.is_empty() {
            return Err(err("unique_player_maximum requires the untargeted source"));
        }
        unique_upkeep_recipient(ctx, map)?
    } else if node_schema == 4 {
        let ability = ctx.current_ability.ok_or_else(|| err("damage_dealer_controller_information needs a trigger"))?;
        if target != ControlTarget::Source || !targets.is_empty() || ability.target_schema.is_some()
            || ability.event != "damage.dealt" || ability.active_zone != "battlefield"
            || !ability.has_capability("continuous.control.combat_damage_dealer_recipient")
            || !ability.has_capability("trigger.event.normalized_damage")
            || !matches!(ability.effects.as_slice(), [node] if node.as_object() == Some(map))
            || map.get("controller") != Some(&serde_json::json!({
                "kind":"damage_dealer_controller_information","schema_version":1
            }))
            || ability.event_condition.as_ref() != Some(&serde_json::json!({"all":[
                {"field":"source_types","op":"contains_any","value":["creature"]},
                {"field":"target_kind","op":"eq","value":"player"},
                {"field":"combat","op":"truthy","value":true},
                {"field":"target","op":"eq","value":"$source.controller"}
            ]}))
        {
            return Err(err("damage_dealer_controller_information requires the exact combat hit to the source controller"));
        }
        RecipientRef::OccurrenceController
    } else {
        parse_recipient(map, node_schema, targets)?
    };

    if node_schema == 2 && !matches!(recipient, RecipientRef::TargetController { .. }) {
        return Err(err(
            "give_control schema_version 2 requires target_controller_information",
        ));
    }
    if node_schema == 1 && !matches!(recipient, RecipientRef::AnnouncedTarget { .. }) {
        return Err(err(
            "give_control schema_version 1 requires announced target controller",
        ));
    }

    if let (
        ControlTarget::Target { slot: t_slot },
        RecipientRef::AnnouncedTarget { slot: r_slot },
    ) = (target, &recipient)
        && t_slot == *r_slot
    {
        return Err(err(
            "give_control `card` and `controller` must reference distinct target slots",
        ));
    }

    Ok(Operation::GiveControl {
        target,
        recipient,
        duration: Duration::ZoneObject,
    })
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::lowering::input::{AbilityIR, CardProgram, CardRecord, FaceIR};
    use _np_rules_native::game::artifacts::{CardType, ControllerRelation, ObjectPredicate};
    use _np_rules_native::game::state::Zone;
    use serde_json::json;

    fn make_ctx_data(event: &str, active_zone: &str) -> (CardRecord, CardProgram) {
        let ability = AbilityIR {
            ability_id: "give-control-test:0".to_string(),
            event: event.to_string(),
            active_zone: active_zone.to_string(),
            ..Default::default()
        };
        let record = CardRecord {
            oracle_id: "give-control-test".to_string(),
            name: "Give Control Test".to_string(),
            layout: "normal".to_string(),
            type_line: "Sorcery".to_string(),
            mana_cost: Some("{2}{U}".to_string()),
            commander_legal: true,
            ..Default::default()
        };
        let program = CardProgram {
            oracle_id: "give-control-test".to_string(),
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

    fn lower(
        schema_version: u16,
        effect: Value,
        targets: &[TargetRequirement],
    ) -> LoweringResult<Operation> {
        let (record, program) = make_ctx_data("resolve", "stack");
        let base = LoweringContext::new(&record, &program, schema_version);
        let ctx = base
            .for_ability(&program.abilities[0])
            .unwrap()
            .for_instruction(0);
        let map = effect.as_object().expect("effect must be object");
        let mut derivs = Vec::new();
        lower_give_control(&ctx, map, targets, &mut derivs)
    }

    fn permanent_req(controller: ControllerRelation) -> TargetRequirement {
        TargetRequirement::Object {
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                controller,
                ..ObjectPredicate::default()
            },
        }
    }

    #[test]
    fn lowers_donate_and_harmless_offering() {
        let donate = json!({
            "op": "give_control",
            "card": "$target.1",
            "controller": "$target.0",
            "schema_version": 1,
            "source": "$source"
        });
        let targets = [
            TargetRequirement::Player,
            permanent_req(ControllerRelation::ContextController),
        ];
        assert_eq!(
            lower(6, donate.clone(), &targets).unwrap(),
            Operation::GiveControl {
                target: ControlTarget::Target { slot: 1 },
                recipient: RecipientRef::AnnouncedTarget { slot: 0 },
                duration: Duration::ZoneObject,
            }
        );

        let opp_targets = [
            TargetRequirement::OpponentPlayer,
            permanent_req(ControllerRelation::ContextController),
        ];
        assert_eq!(
            lower(6, donate, &opp_targets).unwrap(),
            Operation::GiveControl {
                target: ControlTarget::Target { slot: 1 },
                recipient: RecipientRef::AnnouncedTarget { slot: 0 },
                duration: Duration::ZoneObject,
            }
        );
    }

    #[test]
    fn lowers_humble_defector_source_transfer() {
        let humble = json!({
            "op": "give_control",
            "card": "$source.zone_object",
            "controller": "$target.0",
            "schema_version": 1,
            "source": "$source"
        });
        let targets = [TargetRequirement::OpponentPlayer];
        assert_eq!(
            lower(6, humble, &targets).unwrap(),
            Operation::GiveControl {
                target: ControlTarget::Source,
                recipient: RecipientRef::AnnouncedTarget { slot: 0 },
                duration: Duration::ZoneObject,
            }
        );
    }

    #[test]
    fn lowers_starke_of_rath_target_controller_transfer() {
        let starke = json!({
            "op": "give_control",
            "card": "$source.zone_object",
            "controller": {
                "index": 0,
                "kind": "target_controller_information",
                "schema_version": 1
            },
            "schema_version": 2,
            "source": "$source"
        });
        let targets = [TargetRequirement::Object {
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                types_any: vec![CardType::Artifact, CardType::Creature],
                ..ObjectPredicate::default()
            },
        }];
        assert_eq!(
            lower(6, starke, &targets).unwrap(),
            Operation::GiveControl {
                target: ControlTarget::Source,
                recipient: RecipientRef::TargetController { slot: 0 },
                duration: Duration::ZoneObject,
            }
        );
    }

    #[test]
    fn unique_control_requires_matching_upkeep_metric() {
        for name in ["life", "hand_count", "creature_count", "subtype:wizard"] {
            let (record, mut program) = make_ctx_data("step.begin", "battlefield");
            let effect = json!({
                "op":"give_control","card":"$source.zone_object","source":"$source","schema_version":3,
                "controller":{"kind":"unique_player_maximum","metric":name,"schema_version":1}
            });
            let ab = &mut program.abilities[0];
            ab.capability_dependencies.push("condition.player.unique_maximum".into());
            ab.coverage.push("intervening_condition".into());
            ab.effects.push(effect.clone());
            ab.event_condition = Some(json!({"all":[
                {"all":[
                    {"field":"player","op":"eq","value":"$source.controller"},
                    {"field":"step","op":"eq","value":"upkeep"}
                ]},
                {"field":"fixed_public_state_condition","op":"truthy","value":true,"condition":{
                    "amount":1,"counter_name":null,"fact":"unique_player_maximum","fact_parameter":name,
                    "kind":"public_fact_at_least","predicate":null,"quantity":null,"schema_version":4
                }}
            ]}));
            let check = |program: &CardProgram| {
                let mut ctx = LoweringContext::new(&record, program, 6);
                ctx.current_ability = Some(&program.abilities[0]);
                lower_give_control(&ctx, effect.as_object().unwrap(), &[], &mut Vec::new())
            };
            assert!(matches!(check(&program), Ok(Operation::GiveControl {
                target: ControlTarget::Source, recipient: RecipientRef::UniquePlayerMaximum { .. },
                duration: Duration::ZoneObject,
            })));
            program.abilities[0].event_condition.as_mut().unwrap()["all"][1]["condition"]["fact_parameter"]
                = json!("subtype:rogue");
            assert!(check(&program).is_err());
        }
    }

    #[test]
    fn rejects_schema_below_v6_and_deferred_variants() {
        let donate = json!({
            "op": "give_control",
            "card": "$target.1",
            "controller": "$target.0",
            "schema_version": 1,
            "source": "$source"
        });
        let targets = [
            TargetRequirement::Player,
            permanent_req(ControllerRelation::ContextController),
        ];
        assert!(
            lower(5, donate, &targets)
                .unwrap_err()
                .message
                .contains("schema-v6")
        );

        let wild_mammoth = json!({
            "op": "give_control",
            "card": "$source.zone_object",
            "controller": {
                "kind": "unique_player_maximum",
                "metric": "creature_count",
                "schema_version": 1
            },
            "schema_version": 3,
            "source": "$source"
        });
        assert!(
            lower(6, wild_mammoth, &[])
                .unwrap_err()
                .message
                .contains("unique_player_maximum")
        );

        let war_zone = json!({
            "op": "give_control",
            "card": "$source.zone_object",
            "controller": {
                "kind": "damage_dealer_controller_information",
                "schema_version": 1
            },
            "schema_version": 4,
            "source": "$source"
        });
        assert!(
            lower(6, war_zone, &[])
                .unwrap_err()
                .message
                .contains("damage_dealer_controller_information")
        );

        let yes_man = json!({
            "op": "give_control",
            "card": "$source.zone_object",
            "controller": "$target.0",
            "schema_version": 5,
            "source": "$source",
            "source_control_reflexive": {
                "kind": "reflexive_trigger_program",
                "schema_version": 2
            }
        });
        assert!(
            lower(6, yes_man, &[TargetRequirement::OpponentPlayer])
                .unwrap_err()
                .message
                .contains("source_control_reflexive")
        );

        let coveted = json!({
            "op": "give_control",
            "card": "$source.zone_object",
            "controller": "$context.attacking_player",
            "schema_version": 1,
            "source": "$source"
        });
        assert!(
            lower(6, coveted, &[])
                .unwrap_err()
                .message
                .contains("attacking_player")
        );
    }

    #[test]
    fn rejects_mismatched_target_kinds_and_same_slot() {
        let donate = json!({
            "op": "give_control",
            "card": "$target.1",
            "controller": "$target.0",
            "schema_version": 1,
            "source": "$source"
        });
        // Swapped target kinds: permanent at 0, player at 1.
        let swapped = [
            permanent_req(ControllerRelation::ContextController),
            TargetRequirement::Player,
        ];
        assert!(lower(6, donate.clone(), &swapped).is_err());

        // Same slot referenced for both card and controller.
        let same_slot = json!({
            "op": "give_control",
            "card": "$target.0",
            "controller": "$target.0",
            "schema_version": 1,
            "source": "$source"
        });
        assert!(
            lower(6, same_slot, &[TargetRequirement::Player])
                .unwrap_err()
                .message
                .contains("battlefield permanent")
        );
    }
}


fn paid_x_control_node() -> serde_json::Value {
    serde_json::json!({"op":"p2_b7_28_mass_manipulation","p2_b7_28_version":1,"player":"$controller"})
}

pub(in crate::lowering) fn has_paid_x_control_cohort(ability: &crate::lowering::input::AbilityIR) -> bool {
    ability.event == "resolve" && ability.active_zone == "stack"
        && ability.modes.is_empty() && ability.target_schema.is_none()
        && ability.has_capability("spell.mass_manipulation.gain_control_x_target_creatures_or_planeswalkers")
        && ability.effects == [paid_x_control_node()]
}

pub(super) fn lower_paid_x_control_cohort(
    ctx: &crate::lowering::context::LoweringContext<'_>,
    effect: &serde_json::Value,
    targets: &[_np_rules_native::game::artifacts::TargetRequirement],
    groups: &[_np_rules_native::game::artifacts::TargetGroup],
) -> crate::lowering::context::LoweringResult<Option<_np_rules_native::game::artifacts::Operation>> {
    use _np_rules_native::game::artifacts::{Operation, TargetGroup};
    if effect["op"] != "p2_b7_28_mass_manipulation" {
        return Ok(None);
    }
    if ctx.schema_version < 6 || ctx.current_instruction_index != Some(0)
        || ctx.has_instruction_children() || ctx.current_mode.is_some()
        || !ctx.current_ability.is_some_and(has_paid_x_control_cohort)
        || *effect != paid_x_control_node() || !targets.is_empty() || groups != [TargetGroup::paid_x_control_cohort()]
    {
        return Err(crate::lowering::context::err("paid control requires the exact announced creature or planeswalker cohort"));
    }
    Ok(Some(Operation::GainControlAnnouncedPermanents))
}
