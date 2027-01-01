//! Conditional `move_if_in_zone` instruction lowering split from `w7_inst_misc_tail.rs`.

use serde_json::{Map, Value};

use _np_rules_native::game::artifacts::action_targets::TargetRequirement;
use _np_rules_native::game::artifacts::instruction::Operation;
use _np_rules_native::game::artifacts::{ImpulseDuration, TokenDefinition};
use _np_rules_native::game::state::{LibraryPosition, Zone};

use crate::lowering::context::{LoweringContext, LoweringResult, err, str_field};

fn require_exact_keys(
    map: &Map<String, Value>,
    expected: &[&str],
    op_name: &str,
) -> LoweringResult<()> {
    for key in map.keys() {
        if !expected.contains(&key.as_str()) {
            return Err(err(format!("{op_name} has unexpected field `{key}`")));
        }
    }
    for &key in expected {
        if !map.contains_key(key) {
            return Err(err(format!("{op_name} missing required field `{key}`")));
        }
    }
    Ok(())
}

/// Lower strict source-bound `move_if_in_zone` shapes onto existing native
/// `Operation` variants (8/72 corpus occurrences):
/// - Sacrifice shape (5 cards): exact keys
///   `["op", "card", "from", "destination", "required_controller", "transition_kind"]`
///   with `card: "$source.zone_object"`, `from: "battlefield"`,
///   `destination: "graveyard"`, `required_controller: "$controller"`,
///   `transition_kind: "sacrifice"` -> [`Operation::SacrificeSource`].
/// - Exile shape (3 cards): exact keys
///   `["op", "card", "from", "destination"]`
///   with `card: "$source.zone_object"`, `from: "battlefield"`,
///   `destination: "exile"` -> [`Operation::MoveSourceToOwnerZone`].
///
/// All other shapes (event `$context.card` moves, haunt, death-exile,
/// card-specific version flags) fail closed explicitly.
fn ability_has_counter_source_reset(ability: &crate::lowering::input::AbilityIR) -> bool {
    ability.event == "counter.committed_transition.v1" && ability.active_zone == "battlefield"
        && ability.has_capability("trigger.result.source_counter_threshold_reset")
        && ability.has_capability("trigger.event.committed_counter_placement_transition")
        && ability.event_condition.as_ref().is_some_and(|condition|
            crate::lowering::triggers::entry_and_zone::counters::parse_counter_threshold_condition(condition).is_some())
}

pub(crate) fn haunt_pair_count(
    ctx: &LoweringContext<'_>, ability: &crate::lowering::input::AbilityIR,
) -> usize {
    ctx.program.abilities.iter().filter(|other| {
        other.event == "permanent.graveyard.self" && other.active_zone == "battlefield"
            && other.has_capability("trigger.keyword.haunt")
            && other.resolved_face_id() == ability.resolved_face_id()
            && other.effects == [serde_json::json!({
                "op":"move_if_in_zone", "card":"$target.0", "permanent_haunt_version":1
            })]
    }).count()
}

pub(crate) fn lower_move_if_in_zone(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 6 {
        return Err(err("move_if_in_zone requires schema version 6+"));
    }
    if str_field(map, "op") != Some("move_if_in_zone") {
        return Err(err("expected opcode `move_if_in_zone`"));
    }
    if map.contains_key("permanent_haunt_version") {
        let ability = ctx.current_ability.ok_or_else(|| err("haunt lacks its resolving ability"))?;
        let expected = serde_json::json!({
            "op":"move_if_in_zone", "card":"$target.0", "permanent_haunt_version":1
        });
        if expected.as_object() != Some(map) || ability.event != "permanent.graveyard.self"
            || ability.active_zone != "battlefield" || ability.effects.as_slice() != [expected]
            || ability.event_condition.as_ref().is_some_and(|condition| !condition.is_null())
            || ability.trigger_limit.as_ref().is_some_and(|limit| !limit.is_null())
            || !ability.modes.is_empty() || ctx.has_instruction_children()
            || !ctx.has_capability("trigger.keyword.haunt")
            || !ctx.has_capability("target.revalidate_resolution")
            || !crate::lowering::targets::is_creature_target_list(targets)
            || ctx.program.abilities.iter().filter(|other| other.event == "permanent.graveyard"
                && other.active_zone == "exile" && other.resolved_face_id() == ability.resolved_face_id()
                && other.has_coverage("identity_pinned_exiled_haunt_link")).count() != 1
        {
            return Err(err("haunt requires an exact untampered self-death and one creature target"));
        }
        return Ok(Operation::Haunt { target: 0 });
    }
    if map.contains_key("graveyard_arrival_exile_v1") {
        use _np_rules_native::game::artifacts::{AbilityKind, ObjectPredicate, TriggerEvent};
        use _np_rules_native::game::events::{Cardinality, SourceRoster, SubjectRelation, Subscription, Timing, ZoneTiming};
        require_exact_keys(map, &["op", "card", "from", "destination",
            "arrival_identity", "graveyard_arrival_exile_v1"], "move_if_in_zone")?;
        let ability = ctx.current_ability.ok_or_else(|| err("graveyard arrival lacks its trigger"))?;
        if !targets.is_empty()
            || map.get("graveyard_arrival_exile_v1").and_then(Value::as_u64) != Some(1)
            || str_field(map, "card") != Some("$context.card")
            || str_field(map, "arrival_identity") != Some("$context.card_object_identity")
            || str_field(map, "from") != Some("graveyard")
            || str_field(map, "destination") != Some("exile")
            || ability.event != "card.enter_graveyard"
            || !ctx.has_capability("card.exile.public_graveyard")
            || !matches!(crate::lowering::triggers::lower_trigger(ctx, ability)?,
                Some(AbilityKind::Triggered { event: TriggerEvent::Subscription(Subscription {
                    source: SourceRoster::Battlefield, timing: Timing::Zone {
                        transition: ZoneTiming::EnterGraveyard, subject: SubjectRelation::Other,
                        predicate, token: Some(false), mana_value_at_most: None, equipped: None,
                    }, cardinality: Cardinality::EachMember, limit: None, intervening: None,
                }) }) if predicate == ObjectPredicate { zones: vec![Zone::Graveyard], ..Default::default() })
        {
            return Err(err("exile requires the exact other physical graveyard arrival"));
        }
        return Ok(Operation::MoveEventCardToOwnerZone {
            destination: Zone::Exile,
            position: None,
            require_zone_change_counter: true,
        });
    }
    if map.get("expected_object_identity").and_then(Value::as_str) == Some("$context.discarded_logical_object_id") {
        let exact = serde_json::json!({
            "op":"move_if_in_zone","card":"$context.card","destination":"hand",
            "from":"$context.to","expected_object_identity":"$context.discarded_logical_object_id",
        });
        let valid = ctx.current_ability.is_some_and(|ability|
            ability.event == "card.discarded.opponent_effect.self"
                && ability.active_zone == "public_discard_destination"
                && ability.event_condition.is_none() && ability.target_schema.is_none()
                && matches!(ability.effects.as_slice(), [effect] if effect == &exact)
                && ["permanent.return.owner_hand","trigger.source.opponent_effect_discard",
                    "zone.discard.typed_cause","trigger.placement.apnap"]
                    .iter().all(|cap| ability.has_capability(cap)));
        if !valid || !targets.is_empty() || ctx.has_instruction_children()
            || ctx.current_mode.is_some() || ctx.current_instruction_index != Some(0)
            || exact.as_object() != Some(map)
        {
            return Err(err("opponent-effect discard return requires its exact arrival identity and owner"));
        }
        return Ok(Operation::MoveEventCardToOwnerZone {
            destination: Zone::Hand, position: None, require_zone_change_counter: true,
        });
    }
    if map.contains_key("expected_object_identity") {
        let exact = serde_json::json!({
            "op": "move_if_in_zone", "card": "$context.card",
            "expected_object_identity": "$context.card_object_identity",
            "from": "battlefield", "destination": "exile",
        });
        let Some(ability) = ctx.current_ability else {
            return Err(err("counter source exile lacks its resolving ability"));
        };
        if exact.as_object() != Some(map) || !targets.is_empty() || ctx.has_instruction_children()
            || !ability_has_counter_source_reset(ability)
        {
            return Err(err("counter source exile requires the exact committed self transition"));
        }
        // Threshold admission binds the event subject to this same incarnation.
        return Ok(Operation::MoveSourceToOwnerZone { destination: Zone::Exile, position: None });
    }
    // Shape A: controlled self-sacrifice from battlefield to graveyard (5 cards).
    if map.len() == 6 {
        require_exact_keys(
            map,
            &[
                "op",
                "card",
                "from",
                "destination",
                "required_controller",
                "transition_kind",
            ],
            "move_if_in_zone",
        )?;
        if !targets.is_empty() {
            return Err(err(
                "source-bound move_if_in_zone does not accept announced targets",
            ));
        }
        if str_field(map, "card") != Some("$source.zone_object")
            || str_field(map, "from") != Some("battlefield")
            || str_field(map, "destination") != Some("graveyard")
            || str_field(map, "required_controller") != Some("$controller")
            || str_field(map, "transition_kind") != Some("sacrifice")
        {
            return Err(err(
                "move_if_in_zone 6-key sacrifice shape requires $source.zone_object battlefield->graveyard, required_controller=$controller, transition_kind=sacrifice",
            ));
        }
        return Ok(Operation::SacrificeSource);
    }

    // Shape B: self-exile from battlefield to owner's exile (3 cards).
    if map.len() == 4 {
        require_exact_keys(
            map,
            &["op", "card", "from", "destination"],
            "move_if_in_zone",
        )?;
        if !targets.is_empty() {
            return Err(err(
                "source-bound move_if_in_zone does not accept announced targets",
            ));
        }
        if str_field(map, "card") != Some("$source.zone_object")
            || str_field(map, "from") != Some("battlefield")
            || str_field(map, "destination") != Some("exile")
        {
            return Err(err(
                "move_if_in_zone 4-key shape only admits $source.zone_object battlefield->exile (Operation::MoveSourceToOwnerZone)",
            ));
        }
        return Ok(Operation::MoveSourceToOwnerZone {
            destination: Zone::Exile,
            position: None,
        });
    }

    // Shape C: event-carried library move v1/v2 -> Operation::MoveEventCardToOwnerZone (library).
    if map.contains_key("event_library_move_version") {
        let ver = map
            .get("event_library_move_version")
            .and_then(Value::as_u64)
            .ok_or_else(|| {
                err("move_if_in_zone `event_library_move_version` must be an integer (1 or 2)")
            })?;
        match ver {
            1 => require_exact_keys(
                map,
                &[
                    "op",
                    "event_library_move_version",
                    "card",
                    "from",
                    "expected_zone_change_counter",
                    "owner",
                    "destination",
                    "position",
                    "shuffle",
                ],
                "move_if_in_zone",
            )?,
            2 => require_exact_keys(
                map,
                &[
                    "op",
                    "event_library_move_version",
                    "card",
                    "from",
                    "expected_zone_change_counter",
                    "owner",
                    "destination",
                    "position",
                    "shuffle",
                    "composition",
                    "components",
                ],
                "move_if_in_zone",
            )?,
            other => {
                return Err(err(format!(
                    "move_if_in_zone unsupported `event_library_move_version`: {other}"
                )));
            }
        }
        if str_field(map, "card") != Some("$context.card")
            || str_field(map, "from") != Some("$context.to")
            || str_field(map, "expected_zone_change_counter")
                != Some("$context.card_zone_change_counter")
            || str_field(map, "owner") != Some("$context.owner")
            || str_field(map, "destination") != Some("library")
        {
            return Err(err(
                "move_if_in_zone event_library_move requires the original departure role bindings",
            ));
        }
        if ver == 2
            && (str_field(map, "composition") != Some("$context.composition")
                || str_field(map, "components") != Some("$context.event_library_components"))
        {
            return Err(err(
                "move_if_in_zone event_library_move v2 requires composition=`$context.composition` and components=`$context.event_library_components`",
            ));
        }
        let shuffle = map
            .get("shuffle")
            .and_then(Value::as_bool)
            .ok_or_else(|| err("move_if_in_zone `shuffle` must be a boolean"))?;
        let position = match (shuffle, map.get("position")) {
            (true, Some(Value::String(s))) if s == "top" => LibraryPosition::Shuffle,
            (false, Some(Value::String(s))) if s == "top" => LibraryPosition::Top,
            (false, Some(Value::String(s))) if s == "bottom" => LibraryPosition::Bottom,
            (false, Some(Value::Number(n))) => match n.as_u64() {
                Some(ord @ 2..=5) => LibraryPosition::FromTop(ord as usize),
                _ => {
                    return Err(err(
                        "move_if_in_zone event_library_move ordinal `position` must be integer 2..=5",
                    ));
                }
            },
            _ => {
                return Err(err(
                    "move_if_in_zone event_library_move requires valid (position, shuffle) combination",
                ));
            }
        };
        let op = Operation::MoveEventCardToOwnerZone {
            destination: Zone::Library,
            position: Some(position),
            require_zone_change_counter: true,
        };
        op.validate().map_err(|e| err(e.to_string()))?;
        return Ok(op);
    }

    // Shape D: event-carried hand return v1 -> Operation::MoveEventCardToOwnerZone (hand).
    if map.contains_key("event_hand_return_version") {
        require_exact_keys(
            map,
            &[
                "op",
                "event_hand_return_version",
                "card",
                "from",
                "owner",
                "expected_zone_change_counter",
                "destination",
                "composition",
                "components",
            ],
            "move_if_in_zone",
        )?;
        if map
            .get("event_hand_return_version")
            .and_then(Value::as_u64)
            != Some(1)
        {
            return Err(err(
                "move_if_in_zone `event_hand_return_version` must be integer 1",
            ));
        }
        if str_field(map, "card") != Some("$context.card")
            || str_field(map, "from") != Some("$context.to")
            || str_field(map, "owner") != Some("$context.owner")
            || str_field(map, "expected_zone_change_counter")
                != Some("$context.card_zone_change_counter")
            || str_field(map, "destination") != Some("hand")
            || str_field(map, "composition") != Some("$context.composition")
            || str_field(map, "components") != Some("$context.event_library_components")
        {
            return Err(err(
                "move_if_in_zone event_hand_return requires the original departure role bindings",
            ));
        }
        let op = Operation::MoveEventCardToOwnerZone {
            destination: Zone::Hand,
            position: None,
            require_zone_change_counter: true,
        };
        op.validate().map_err(|e| err(e.to_string()))?;
        return Ok(op);
    }

    // Shape E: death arrival exile v1 -> Operation::ExileDeathArrivals.
    if map.contains_key("death_exile_version") {
        require_exact_keys(
            map,
            &["op", "death_exile_version", "death_exile_arrivals"],
            "move_if_in_zone",
        )?;
        if map.get("death_exile_version").and_then(Value::as_u64) != Some(1) {
            return Err(err(
                "move_if_in_zone `death_exile_version` must be integer 1",
            ));
        }
        if str_field(map, "death_exile_arrivals") != Some("$context.death_exile_arrivals") {
            return Err(err(
                "move_if_in_zone `death_exile_arrivals` must be `$context.death_exile_arrivals`",
            ));
        }
        let op = Operation::ExileDeathArrivals;
        op.validate().map_err(|e| err(e.to_string()))?;
        return Ok(op);
    }

    // Shape F: discarded card exile for play v1/v2 -> Operation::ExileDiscardedCardForPlay.
    if map.contains_key("discarded_card_play_version") {
        require_exact_keys(
            map,
            &[
                "op",
                "discarded_card_play_version",
                "card",
                "discard_destination",
                "discard_zone_change_counter",
                "discard_owner",
                "discarded_card_madness_arrival",
                "from",
                "destination",
            ],
            "move_if_in_zone",
        )?;
        let duration = match map
            .get("discarded_card_play_version")
            .and_then(Value::as_u64)
        {
            Some(1) => ImpulseDuration::ThisTurn,
            Some(2) => ImpulseDuration::UntilEndOfNextTurn,
            other => {
                return Err(err(format!(
                    "move_if_in_zone unsupported `discarded_card_play_version`: {other:?}"
                )));
            }
        };
        if str_field(map, "card") != Some("$context.card")
            || str_field(map, "discard_destination") != Some("$context.to")
            || str_field(map, "discard_zone_change_counter")
                != Some("$context.card_zone_change_counter")
            || str_field(map, "discard_owner") != Some("$context.owner")
            || str_field(map, "discarded_card_madness_arrival")
                != Some("$context.discarded_card_madness_arrival")
            || str_field(map, "from") != Some("graveyard")
            || str_field(map, "destination") != Some("exile")
        {
            return Err(err(
                "move_if_in_zone discarded_card_play requires the exact committed discard role bindings",
            ));
        }
        let op = Operation::ExileDiscardedCardForPlay { duration };
        op.validate().map_err(|e| err(e.to_string()))?;
        return Ok(op);
    }

    // Shape G: optional death-arrival exile + conditional graveyard-to-hand return v1
    // (Greenwarden of Murasa) -> Operation::ExileDeathArrivalsThenReturnTargetToHand.
    if map.contains_key("optional_death_exile_owned_return_version") {
        require_exact_keys(
            map,
            &["op", "card", "optional_death_exile_owned_return_version"],
            "move_if_in_zone",
        )?;
        if map
            .get("optional_death_exile_owned_return_version")
            .and_then(Value::as_u64)
            != Some(1)
        {
            return Err(err(
                "move_if_in_zone `optional_death_exile_owned_return_version` must be integer 1",
            ));
        }
        if str_field(map, "card") != Some("$target.0") {
            return Err(err(
                "move_if_in_zone optional_death_exile_owned_return requires card=`$target.0`",
            ));
        }
        if targets.len() != 1 {
            return Err(err(
                "move_if_in_zone optional_death_exile_owned_return requires exactly 1 announced target",
            ));
        }
        let op = Operation::ExileDeathArrivalsThenReturnTargetToHand { target: 0 };
        op.validate().map_err(|e| err(e.to_string()))?;
        return Ok(op);
    }

    // Shape H: shuffle permanent into owner's library then owner discovers its LKI MV
    // (Zoyowa's Justice) -> Operation::ShuffleTargetIntoLibraryThenOwnerDiscovers.
    if map.contains_key("zoyowas_justice_version") {
        require_exact_keys(map, &["op", "zoyowas_justice_version"], "move_if_in_zone")?;
        if map.get("zoyowas_justice_version").and_then(Value::as_u64) != Some(1) {
            return Err(err(
                "move_if_in_zone `zoyowas_justice_version` must be integer 1",
            ));
        }
        if targets.len() != 1 {
            return Err(err(
                "move_if_in_zone zoyowas_justice requires exactly 1 announced permanent target",
            ));
        }
        let op = Operation::ShuffleTargetIntoLibraryThenOwnerDiscovers { target: 0 };
        op.validate().map_err(|e| err(e.to_string()))?;
        return Ok(op);
    }

    // Shape I: reanimate any-number graveyard creature/planeswalker targets with total-MV
    // damage to controller (Command the Dreadhorde) -> Operation::ReanimateGraveyardTargetsWithSelfDamage.
    if map.contains_key("command_the_dreadhorde_version") {
        require_exact_keys(
            map,
            &["op", "command_the_dreadhorde_version"],
            "move_if_in_zone",
        )?;
        if map
            .get("command_the_dreadhorde_version")
            .and_then(Value::as_u64)
            != Some(1)
        {
            return Err(err(
                "move_if_in_zone `command_the_dreadhorde_version` must be integer 1",
            ));
        }
        let op = Operation::ReanimateGraveyardTargetsWithSelfDamage;
        op.validate().map_err(|e| err(e.to_string()))?;
        return Ok(op);
    }

    Err(err(
        "move_if_in_zone shape requires an unrepresented context/zone-change Operation variant",
    ))
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::lowering::input::{AbilityIR, CardProgram, CardRecord, FaceIR};
    use serde_json::json;
    fn make_ctx_data(effects: Vec<Value>) -> (CardRecord, CardProgram) {
        let ability = AbilityIR {
            key: "card-w7:resolve:front:n1".to_string(),
            ability_id: "card-w7:resolve:front:n1".to_string(),
            face_id: Some("front".to_string()),
            event: "resolve".to_string(),
            active_zone: "stack".to_string(),
            destination: Some("graveyard".to_string()),
            trust_level: "trusted".to_string(),
            coverage: vec!["generated_oracle_ir".to_string()],
            effects,
            provenance: json!({ "face_id": "front" }),
            ..Default::default()
        };
        let record = CardRecord {
            oracle_id: "card-w7".to_string(),
            name: "Test W7 Card".to_string(),
            layout: "normal".to_string(),
            type_line: "Creature — Artificer".to_string(),
            mana_cost: Some("{2}{W}{W}".to_string()),
            commander_legal: true,
            ..Default::default()
        };
        let program = CardProgram {
            oracle_id: "card-w7".to_string(),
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

    fn as_map(val: &Value) -> &Map<String, Value> {
        val.as_object().expect("test payload must be object")
    }

    #[test]
    fn haunt_lowering_requires_paired_self_death_and_exact_exile_occurrence() {
        use _np_rules_native::game::artifacts::{AbilityKind, TriggerEvent};
        let payload = json!({"op":"move_if_in_zone", "card":"$target.0", "permanent_haunt_version":1});
        let (record, mut program) = make_ctx_data(vec![payload.clone()]);
        let setup = &mut program.abilities[0];
        setup.event = "permanent.graveyard.self".into();
        setup.active_zone = "battlefield".into();
        setup.destination = None;
        setup.capability_dependencies = vec!["trigger.keyword.haunt".into(), "target.revalidate_resolution".into()];
        program.abilities.push(AbilityIR {
            face_id: Some("front".into()), active_zone: "exile".into(), event: "permanent.graveyard".into(),
            coverage: vec!["identity_pinned_exiled_haunt_link".into()],
            capability_dependencies: vec!["trigger.event.normalized_zone_change".into()],
            event_condition: Some(json!({"field":"haunted_permanent_departure", "op":"eq", "value":true})),
            ..Default::default()
        });
        let base = LoweringContext::new(&record, &program, 6);
        let context = base.for_ability(&program.abilities[0]).unwrap().for_instruction(0);
        let run = |node: &Value, targets: &[TargetRequirement]| {
            lower_move_if_in_zone(&context, as_map(node), targets, &mut vec![])
        };
        assert_eq!(run(&payload, &[TargetRequirement::Creature]).unwrap(), Operation::Haunt { target: 0 });
        assert!(run(&payload, &[TargetRequirement::Player]).is_err());
        let mut changed = payload;
        changed["card"] = json!("$target.1");
        assert!(run(&changed, &[TargetRequirement::Creature]).is_err());
        let companion = &program.abilities[1];
        assert_eq!(crate::lowering::triggers::lower_trigger(&base, companion).unwrap(),
            Some(AbilityKind::Triggered { event: TriggerEvent::HauntedPermanentDied }));
        let mut near = companion.clone();
        near.event_condition = Some(json!({"field":"haunted_permanent_departure", "op":"eq", "value":false}));
        assert!(crate::lowering::triggers::lower_trigger(&base, &near).is_err());
    }

    #[test]
    fn other_graveyard_arrival_exile_rejects_wrong_identity_or_source_scope() {
        let effect = json!({
            "op":"move_if_in_zone", "card":"$context.card", "from":"graveyard",
            "destination":"exile", "arrival_identity":"$context.card_object_identity",
            "graveyard_arrival_exile_v1":1
        });
        let (record, mut program) = make_ctx_data(vec![effect.clone()]);
        let ability = &mut program.abilities[0];
        ability.event = "card.enter_graveyard".into();
        ability.active_zone = "battlefield".into();
        ability.destination = None;
        ability.coverage.push("current_ability_fragment_required".into());
        ability.capability_dependencies.push("card.exile.public_graveyard".into());
        ability.event_condition = Some(json!({"all":[
            {"field":"token","op":"eq","value":false},
            {"field":"card","op":"ne","value":"$source.ref"}
        ]}));
        let context = LoweringContext::new(&record, &program, 6)
            .for_ability(&program.abilities[0]).unwrap().for_instruction(0);
        assert_eq!(lower_move_if_in_zone(&context, as_map(&effect), &[], &mut vec![]).unwrap(),
            Operation::MoveEventCardToOwnerZone {
                destination: Zone::Exile, position: None, require_zone_change_counter: true,
            });
        for (field, invalid) in [
            ("from", json!("battlefield")),
            ("arrival_identity", json!("$source.ref")),
            ("graveyard_arrival_exile_v1", json!(2)),
        ] {
            let mut malformed = effect.clone();
            malformed[field] = invalid;
            assert!(lower_move_if_in_zone(&context, as_map(&malformed), &[], &mut vec![]).is_err());
        }
    }

    #[test]
    fn move_if_in_zone_lowers_sacrifice_and_exile_and_rejects_adjacent() {
        let sac_payload = json!({
            "op": "move_if_in_zone",
            "card": "$source.zone_object",
            "from": "battlefield",
            "destination": "graveyard",
            "required_controller": "$controller",
            "transition_kind": "sacrifice"
        });
        let exile_payload = json!({
            "op": "move_if_in_zone",
            "card": "$source.zone_object",
            "from": "battlefield",
            "destination": "exile"
        });
        let (rec, prog) = make_ctx_data(vec![sac_payload.clone(), exile_payload.clone()]);
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        let mut derivs = Vec::new();

        assert_eq!(
            lower_move_if_in_zone(&ctx, as_map(&sac_payload), &[], &mut derivs).unwrap(),
            Operation::SacrificeSource
        );
        assert_eq!(
            lower_move_if_in_zone(&ctx, as_map(&exile_payload), &[], &mut derivs).unwrap(),
            Operation::MoveSourceToOwnerZone {
                destination: Zone::Exile,
                position: None,
            }
        );

        // Reject wrong transition_kind.
        let bad_kind = json!({
            "op": "move_if_in_zone",
            "card": "$source.zone_object",
            "from": "battlefield",
            "destination": "graveyard",
            "required_controller": "$controller",
            "transition_kind": "destroy"
        });
        assert!(lower_move_if_in_zone(&ctx, as_map(&bad_kind), &[], &mut derivs).is_err());

        // Reject non-source 4-key exile.
        let bad_card = json!({
            "op": "move_if_in_zone",
            "card": "$target.0",
            "from": "battlefield",
            "destination": "exile"
        });
        assert!(lower_move_if_in_zone(&ctx, as_map(&bad_card), &[], &mut derivs).is_err());

        // Reject 4-key graveyard (not exile).
        let bad_dest = json!({
            "op": "move_if_in_zone",
            "card": "$source.zone_object",
            "from": "battlefield",
            "destination": "graveyard"
        });
        assert!(lower_move_if_in_zone(&ctx, as_map(&bad_dest), &[], &mut derivs).is_err());

        // Reject context-card library move with incomplete fields.
        let ctx_move = json!({
            "op": "move_if_in_zone",
            "card": "$context.card",
            "from": "$context.to",
            "destination": "library",
            "event_library_move_version": 1
        });
        assert!(lower_move_if_in_zone(&ctx, as_map(&ctx_move), &[], &mut derivs).is_err());

        // Event library move v1 (shuffle) and v2 (bottom / ordinal).
        let lib_shuffle = json!({
            "op": "move_if_in_zone",
            "event_library_move_version": 1,
            "card": "$context.card",
            "from": "$context.to",
            "expected_zone_change_counter": "$context.card_zone_change_counter",
            "owner": "$context.owner",
            "destination": "library",
            "position": "top",
            "shuffle": true
        });
        assert_eq!(
            lower_move_if_in_zone(&ctx, as_map(&lib_shuffle), &[], &mut derivs).unwrap(),
            Operation::MoveEventCardToOwnerZone {
                destination: Zone::Library,
                position: Some(LibraryPosition::Shuffle),
                require_zone_change_counter: true,
            }
        );

        let lib_v2_ord = json!({
            "op": "move_if_in_zone",
            "event_library_move_version": 2,
            "card": "$context.card",
            "from": "$context.to",
            "expected_zone_change_counter": "$context.card_zone_change_counter",
            "owner": "$context.owner",
            "destination": "library",
            "position": 3,
            "shuffle": false,
            "composition": "$context.composition",
            "components": "$context.event_library_components"
        });
        assert_eq!(
            lower_move_if_in_zone(&ctx, as_map(&lib_v2_ord), &[], &mut derivs).unwrap(),
            Operation::MoveEventCardToOwnerZone {
                destination: Zone::Library,
                position: Some(LibraryPosition::FromTop(3)),
                require_zone_change_counter: true,
            }
        );

        let bad_shuffle = json!({
            "op": "move_if_in_zone",
            "event_library_move_version": 1,
            "card": "$context.card",
            "from": "$context.to",
            "expected_zone_change_counter": "$context.card_zone_change_counter",
            "owner": "$context.owner",
            "destination": "library",
            "position": "bottom",
            "shuffle": true
        });
        assert!(lower_move_if_in_zone(&ctx, as_map(&bad_shuffle), &[], &mut derivs).is_err());

        // Event hand return v1.
        let hand_ret = json!({
            "op": "move_if_in_zone",
            "event_hand_return_version": 1,
            "card": "$context.card",
            "from": "$context.to",
            "owner": "$context.owner",
            "expected_zone_change_counter": "$context.card_zone_change_counter",
            "destination": "hand",
            "composition": "$context.composition",
            "components": "$context.event_library_components"
        });
        assert_eq!(
            lower_move_if_in_zone(&ctx, as_map(&hand_ret), &[], &mut derivs).unwrap(),
            Operation::MoveEventCardToOwnerZone {
                destination: Zone::Hand,
                position: None,
                require_zone_change_counter: true,
            }
        );

        // Death exile arrivals v1.
        let death_exile = json!({
            "op": "move_if_in_zone",
            "death_exile_version": 1,
            "death_exile_arrivals": "$context.death_exile_arrivals"
        });
        assert_eq!(
            lower_move_if_in_zone(&ctx, as_map(&death_exile), &[], &mut derivs).unwrap(),
            Operation::ExileDeathArrivals
        );

        // Discarded card play v1 (ThisTurn) and v2 (UntilEndOfNextTurn).
        let discard_v1 = json!({
            "op": "move_if_in_zone",
            "discarded_card_play_version": 1,
            "card": "$context.card",
            "discard_destination": "$context.to",
            "discard_zone_change_counter": "$context.card_zone_change_counter",
            "discard_owner": "$context.owner",
            "discarded_card_madness_arrival": "$context.discarded_card_madness_arrival",
            "from": "graveyard",
            "destination": "exile"
        });
        assert_eq!(
            lower_move_if_in_zone(&ctx, as_map(&discard_v1), &[], &mut derivs).unwrap(),
            Operation::ExileDiscardedCardForPlay {
                duration: ImpulseDuration::ThisTurn,
            }
        );

        let discard_v2 = json!({
            "op": "move_if_in_zone",
            "discarded_card_play_version": 2,
            "card": "$context.card",
            "discard_destination": "$context.to",
            "discard_zone_change_counter": "$context.card_zone_change_counter",
            "discard_owner": "$context.owner",
            "discarded_card_madness_arrival": "$context.discarded_card_madness_arrival",
            "from": "graveyard",
            "destination": "exile"
        });
        assert_eq!(
            lower_move_if_in_zone(&ctx, as_map(&discard_v2), &[], &mut derivs).unwrap(),
            Operation::ExileDiscardedCardForPlay {
                duration: ImpulseDuration::UntilEndOfNextTurn,
            }
        );

        // Reject unsupported discarded_card_play_version.
        let bad_discard_v3 = json!({
            "op": "move_if_in_zone",
            "discarded_card_play_version": 3,
            "card": "$context.card",
            "discard_destination": "$context.to",
            "discard_zone_change_counter": "$context.card_zone_change_counter",
            "discard_owner": "$context.owner",
            "discarded_card_madness_arrival": "$context.discarded_card_madness_arrival",
            "from": "graveyard",
            "destination": "exile"
        });
        assert!(lower_move_if_in_zone(&ctx, as_map(&bad_discard_v3), &[], &mut derivs).is_err());

        // Reject targets on source-bound Shapes A and B.
        assert!(
            lower_move_if_in_zone(
                &ctx,
                as_map(&sac_payload),
                &[TargetRequirement::Player],
                &mut derivs
            )
            .is_err()
        );
        assert!(
            lower_move_if_in_zone(
                &ctx,
                as_map(&exile_payload),
                &[TargetRequirement::Player],
                &mut derivs
            )
            .is_err()
        );

        // Allow announced targets on non-source Shapes C–F admitted by runtime.
        assert_eq!(
            lower_move_if_in_zone(
                &ctx,
                as_map(&lib_shuffle),
                &[TargetRequirement::Player],
                &mut derivs
            )
            .unwrap(),
            Operation::MoveEventCardToOwnerZone {
                destination: Zone::Library,
                position: Some(LibraryPosition::Shuffle),
                require_zone_change_counter: true,
            }
        );
        assert_eq!(
            lower_move_if_in_zone(
                &ctx,
                as_map(&death_exile),
                &[TargetRequirement::Player],
                &mut derivs
            )
            .unwrap(),
            Operation::ExileDeathArrivals
        );

        // Keep unsupported shapes fail-closed even when targets are present.
        let unsupported = json!({
            "op": "move_if_in_zone",
            "card": "$target.0",
            "destination": "exile"
        });
        assert!(
            lower_move_if_in_zone(
                &ctx,
                as_map(&unsupported),
                &[TargetRequirement::Player],
                &mut derivs
            )
            .is_err()
        );

        // Shape G: Greenwarden of Murasa (optional_death_exile_owned_return_version = 1).
        let greenwarden = json!({
            "op": "move_if_in_zone",
            "card": "$target.0",
            "optional_death_exile_owned_return_version": 1
        });
        assert_eq!(
            lower_move_if_in_zone(
                &ctx,
                as_map(&greenwarden),
                &[TargetRequirement::Player],
                &mut derivs
            )
            .unwrap(),
            Operation::ExileDeathArrivalsThenReturnTargetToHand { target: 0 }
        );
        assert!(lower_move_if_in_zone(&ctx, as_map(&greenwarden), &[], &mut derivs).is_err());

        let bad_greenwarden = json!({
            "op": "move_if_in_zone",
            "card": "$target.0",
            "optional_death_exile_owned_return_version": 2
        });
        assert!(
            lower_move_if_in_zone(
                &ctx,
                as_map(&bad_greenwarden),
                &[TargetRequirement::Player],
                &mut derivs
            )
            .is_err()
        );

        // Shape H: Zoyowa's Justice (zoyowas_justice_version = 1).
        let zoyowa = json!({
            "op": "move_if_in_zone",
            "zoyowas_justice_version": 1
        });
        assert_eq!(
            lower_move_if_in_zone(
                &ctx,
                as_map(&zoyowa),
                &[TargetRequirement::Player],
                &mut derivs
            )
            .unwrap(),
            Operation::ShuffleTargetIntoLibraryThenOwnerDiscovers { target: 0 }
        );
        assert!(lower_move_if_in_zone(&ctx, as_map(&zoyowa), &[], &mut derivs).is_err());

        // Shape I: Command the Dreadhorde (command_the_dreadhorde_version = 1).
        let dreadhorde = json!({
            "op": "move_if_in_zone",
            "command_the_dreadhorde_version": 1
        });
        assert_eq!(
            lower_move_if_in_zone(&ctx, as_map(&dreadhorde), &[], &mut derivs).unwrap(),
            Operation::ReanimateGraveyardTargetsWithSelfDamage
        );
        let bad_dreadhorde = json!({
            "op": "move_if_in_zone",
            "command_the_dreadhorde_version": 1,
            "extra": true
        });
        assert!(lower_move_if_in_zone(&ctx, as_map(&bad_dreadhorde), &[], &mut derivs).is_err());
    }
}
