//! Manifest and cloak opcode lowerers (CR 701.34/701.58/701.59).

use std::collections::BTreeSet;

use serde_json::{Map, Value};

use _np_rules_native::game::artifacts::action_targets::TargetRequirement;
use _np_rules_native::game::artifacts::instruction::{Operation};
use _np_rules_native::game::artifacts::{AbilityDefinition, AbilityKind, TokenDefinition};

use crate::lowering::context::{LoweringContext, LoweringResult, err, exact_keys, str_field};
use crate::lowering::input::AbilityIR;

const MANIFEST_CAPABILITY: &str = "keyword_action.manifest.card";
const DREAD_CAPABILITY: &str = "keyword_action.manifest_dread";
const COUNTERS_CAPABILITY: &str = "keyword_action.manifest.result_counters";

/// The fixed v1 graveyard descriptor has no optional bit. Recover it only
/// from the verified sentence and exact neighboring Manifest Dread operand.
pub(crate) fn has_optional_permanent_return(ctx: &LoweringContext<'_>, effect: &Map<String, Value>) -> bool {
    let Some(ability) = ctx.current_ability else { return false };
    let Some(face) = ctx.face else { return false };
    let [dread, followup] = ability.effects.as_slice() else { return false };
    if ctx.schema_version < 6 || ctx.current_instruction_index != Some(1)
        || ctx.has_instruction_children() || ctx.current_mode.is_some()
        || ability.event != "resolve" || ability.active_zone != "stack"
        || !ability.has_capability(MANIFEST_CAPABILITY) || !ability.has_capability(DREAD_CAPABILITY)
        || !ability.has_capability("zone.return.own_graveyard_choice")
        || *dread != serde_json::json!({"op": "manifest_card", "mode": "dread", "player": "$controller"})
        || followup.as_object() != Some(effect)
        || *followup != serde_json::json!({
            "op": "choose_own_graveyard_return", "player": "$controller",
            "selection": {"schema_version": 1, "types_any": [
                "artifact", "battle", "creature", "enchantment", "land", "planeswalker"
            ]}
        })
    {
        return false;
    }
    let mut lines = face.oracle_text.lines();
    lines.next().is_some_and(|line|
        crate::lowering::cast_permissions::without_parenthetical_reminder(line) == "Manifest dread.")
        && lines.next() == Some("You may return a permanent card from your graveyard to your hand.")
        && lines.next().is_none()
}

/// Bind source and native instruction inventories for one authored body.
fn matches_dread_body(source: &[Value], instructions: &[Operation], counters: bool) -> Option<bool> {
    let mut authored = source.iter().filter_map(|effect| {
        let map = effect.as_object()?;
        if !matches!(str_field(map, "op"), Some("manifest_card" | "manifest"))
            || str_field(map, "mode") != Some("dread")
            || str_field(map, "player") != Some("$controller")
        {
            return None;
        }
        if exact_keys(map, &["op", "mode", "player"]) {
            return Some(Operation::ManifestDread);
        }
        if !counters || str_field(map, "op") != Some("manifest_card")
            || !exact_keys(map, &["op", "mode", "player", "manifest_result_counters"])
        {
            return None;
        }
        let rider = map["manifest_result_counters"].as_object()?;
        if !exact_keys(rider, &["count", "schema_version"]) || rider["schema_version"].as_u64() != Some(1) {
            return None;
        }
        let count = u32::try_from(rider["count"].as_u64()?).ok().filter(|count| *count > 0)?;
        Some(Operation::ManifestDreadWithCounters { count })
    }).peekable();
    let present = authored.peek().is_some();
    instructions.iter().filter(|op| matches!(op,
        Operation::ManifestDread | Operation::ManifestDreadWithCounters { .. }
            | Operation::ManifestDreadAttachSource
    )).cloned().eq(authored).then_some(present)
}

fn matches_dread_source(source: &AbilityIR, native: &AbilityDefinition) -> Option<bool> {
    if source.key != native.id
        || !source.has_capability(MANIFEST_CAPABILITY)
        || !source.has_capability(DREAD_CAPABILITY)
        || !matches!(native.kind, AbilityKind::Spell | AbilityKind::Triggered { .. })
    {
        return None;
    }
    let counters = source.has_capability(COUNTERS_CAPABILITY)
        && source.event == "room.door_unlocked"
        && matches!(native.kind, AbilityKind::Triggered {
            event: _np_rules_native::game::artifacts::TriggerEvent::SelfRoomUnlocked { door: Some(_) },
        });
    let mut present = matches_dread_body(&source.effects, &native.instructions, counters)?;
    if !native.modes.is_empty() {
        let authored = source.target_schema.as_ref()?.get("modes")?.as_object()?;
        if authored.len() != native.modes.len()
            || (!source.modes.is_empty() && source.modes.len() != authored.len())
        {
            return None;
        }
        for (index, mode) in native.modes.iter().enumerate() {
            // The schema uses one-based names while lower_mode_entry assigns
            // zero-based ModeId values in the same printed order.
            let ordinal = usize::from(mode.id.0).checked_add(1)?;
            if ordinal != index + 1 {
                return None;
            }
            let key = format!("mode_{ordinal}");
            let body = authored.get(&key)?;
            if !source.modes.is_empty() {
                let mut mirrors = source.modes.iter().filter(|row| row["mode_id"].as_str() == Some(key.as_str()));
                let mirror = mirrors.next()?;
                if mirrors.next().is_some() || mirror.get("definition") != Some(body) {
                    return None;
                }
            }
            let owns_dread = matches_dread_body(body.get("effects")?.as_array()?, &mode.instructions, counters)?;
            if owns_dread && (!mode.targets.is_empty() || !mode.target_groups.is_empty()) {
                return None;
            }
            present |= owns_dread;
        }
    }
    Some(present)
}

/// Stock records both action labels for this checked native Manifest Dread.
/// An unbound opcode, a different mode, or a plain Manifest does not prove it.
pub(crate) fn reconcile_dread_keywords<'a>(
    schema_version: u16,
    expected: &BTreeSet<String>,
    source: &[AbilityIR],
    faces: impl IntoIterator<Item = (&'a str, &'a [AbilityDefinition])>,
    actual: &mut BTreeSet<String>,
) {
    if schema_version < 6 || !expected.contains("manifest") || !expected.contains("manifest dread") {
        return;
    }
    if faces.into_iter().any(|(face, bodies)| {
        source.iter().filter(|ability| ability.resolved_face_id() == Some(face)).any(|ability| {
            bodies.iter().find(|body| body.id == ability.key)
                .is_some_and(|body| matches_dread_source(ability, body) == Some(true))
        })
    }) {
        actual.insert("manifest".into());
        actual.insert("manifest dread".into());
    }
}


fn require_exact_keys(op: &str, map: &Map<String, Value>, expected: &[&str]) -> LoweringResult<()> {
    if exact_keys(map, expected) {
        Ok(())
    } else {
        Err(err(format!(
            "{op} has unexpected fields: got {:?}, expected {:?}",
            map.keys().collect::<BTreeSet<_>>(),
            expected
        )))
    }
}

fn reject_manifest_riders(map: &Map<String, Value>) -> LoweringResult<()> {
    if map.contains_key("manifest_attachment_version") {
        return Err(err(
            "manifest_card with `manifest_attachment_version` is outside the closed Operation::ManifestTop contract (CR 701.34/701.58)",
        ));
    }
    if map.contains_key("manifest_aura_version") {
        return Err(err(
            "manifest_card with `manifest_aura_version` is outside the closed Operation::ManifestTop contract (CR 701.34)",
        ));
    }
    if map.contains_key("manifest_result_counters") {
        return Err(err(
            "manifest_card with `manifest_result_counters` is outside the closed Operation::ManifestTop contract (CR 701.34)",
        ));
    }
    Ok(())
}

/// Strictly validate the closed controller `manifest_dread` carrier shape
/// (CR 701.58) before failing closed on the missing native runtime contract.
///
/// Enforces schema v6+, exact keys `["op", "mode", "player"]`,
/// `op` in `{"manifest_card", "manifest"}`, `mode == "dread"`,
/// `player == "$controller"`, zero targets, and no rider fields.
fn validate_manifest_dread_carrier(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
) -> LoweringResult<()> {
    reject_manifest_riders(map)?;
    if ctx.schema_version < 6 {
        return Err(err("manifest_dread requires schema version 6+"));
    }
    require_exact_keys("manifest_dread", map, &["op", "mode", "player"])?;
    if !matches!(str_field(map, "op"), Some("manifest_card" | "manifest")) {
        return Err(err(
            "manifest_dread requires `op: \"manifest_card\"` or `\"manifest\"`",
        ));
    }
    if str_field(map, "mode") != Some("dread") {
        return Err(err(
            "manifest_dread requires `mode: \"dread\"` (CR 701.58)",
        ));
    }
    if str_field(map, "player") != Some("$controller") {
        return Err(err("manifest_dread requires `player: \"$controller\"`"));
    }
    if !targets.is_empty() {
        return Err(err(format!(
            "manifest_dread expects 0 target requirements, got {}",
            targets.len()
        )));
    }
    Ok(())
}

/// Lower plain `manifest` / `manifest_card` (CR 701.34) into
/// [`Operation::ManifestTop`].
///
/// Admits schema v6+, `mode == "top"`, `player == "$controller"`, and no
/// targets. Routes `mode == "dread"` through [`lower_manifest_dread`] into
/// [`Operation::ManifestDread`]. Keeps `death_counter_count` and
/// unverified rider combinations closed. Parsed riders still require runtime admission.
pub(crate) fn lower_manifest(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version >= 6 && targets.is_empty()
        && str_field(map, "op") == Some("manifest_card")
        && str_field(map, "player") == Some("$controller")
        && ctx.has_capability("keyword_action.manifest.card")
    {
        if exact_keys(map, &["op","mode","player","manifest_attachment_version"])
            && str_field(map, "mode") == Some("dread")
            && map["manifest_attachment_version"].as_u64() == Some(1)
            && ctx.has_capability("keyword_action.manifest_dread")
            && ctx.has_capability("keyword_action.manifest_dread.attach_equipment")
            && ctx.current_ability.is_some_and(|ab| ab.event == "permanent.enter.self" && ab.active_zone == "battlefield")
        {
            return Ok(Operation::ManifestDreadAttachSource);
        }
        if exact_keys(map, &["op", "mode", "player", "manifest_result_counters"])
            && str_field(map, "mode") == Some("dread")
            && ctx.has_capability("keyword_action.manifest_dread")
            && ctx.has_capability("keyword_action.manifest.result_counters")
            && crate::lowering::layouts_extra::has_checked_room_unlock(ctx)
        {
            let rider = map["manifest_result_counters"].as_object()
                .filter(|rider| exact_keys(rider, &["count", "schema_version"])
                    && rider["schema_version"].as_u64() == Some(1))
                .ok_or_else(|| err("manifest dread counters require one versioned fixed result"))?;
            let count = rider["count"].as_u64().and_then(|count| u32::try_from(count).ok())
                .filter(|count| *count > 0).ok_or_else(|| err("invalid manifest dread counter count"))?;
            return Ok(Operation::ManifestDreadWithCounters { count });
        }
        if exact_keys(map, &["op","mode","player","manifest_result_counters"])
            && str_field(map, "mode") == Some("top")
            && ctx.has_capability("keyword_action.manifest.result_counters")
            && crate::lowering::context::is_spell_source(ctx)
            && let Some(rider) = map["manifest_result_counters"].as_object()
            && exact_keys(rider, &["count","schema_version"]) && rider["schema_version"].as_u64() == Some(1)
        {
            use _np_rules_native::game::artifacts::quantity::{AmountExpr, BoundAmountRef};
            let amount = match rider["count"].as_i64() {
                Some(n @ (1 | 2)) => AmountExpr::Fixed(n as i32),
                None if rider["count"] == serde_json::json!({
                    "kind":"cast_x_effect_amount","schema_version":1,"coefficient":1
                }) && ctx.has_capability("quantity_expression.declared_effect_amount") => {
                    super::super::helpers::require_announced_x(ctx)?;
                    AmountExpr::Captured(BoundAmountRef::AnnouncedX)
                }
                _ => return Err(err("unsupported manifest_result_counters amount")),
            };
            return Ok(Operation::ManifestTopWithCounters { amount });
        }
    }
    if ctx.schema_version >= 6 && crate::lowering::context::is_spell_source(ctx)
        && matches!(targets, [TargetRequirement::Creature] | [TargetRequirement::Object { .. }])
        && let Some(ability) = ctx.current_ability
        && let [prefix, result] = ability.effects.as_slice()
        && ctx.current_instruction_index == Some(1)
        && ctx.has_capability("keyword_action.manifest.card")
        && result.as_object() == Some(map)
    {
        let other = serde_json::json!({"index":0,"kind":"target_controller_information","schema_version":1});
        for (before, mode, dread) in [("exile_permanent","top",false), ("destroy","dread",true)] {
            if *prefix == serde_json::json!({"op":before,"card":"$target.0"})
                && *result == serde_json::json!({"op":"manifest_card","mode":mode,"player":other})
                && (!dread || ctx.has_capability("keyword_action.manifest_dread"))
            {
                return Ok(Operation::ManifestForTargetController { dread });
            }
        }
        if *prefix == serde_json::json!({"op":"return_permanent_targets_to_owner_hand","cards":"$targets","maximum_targets":1})
            && *result == serde_json::json!({"op":"manifest_card","mode":"dread","player":"$controller"})
            && ctx.has_capability("keyword_action.manifest_dread")
        {
            return Ok(Operation::ManifestDread);
        }
    }
    if map.contains_key("manifest_aura_version") {
        if map.contains_key("manifest_attachment_version")
            || map.contains_key("manifest_result_counters")
        {
            return Err(err(
                "manifest_card with `manifest_aura_version` cannot combine other manifest riders",
            ));
        }
        if str_field(map, "mode") != Some("top") {
            return Err(err(
                "manifest_card with `manifest_aura_version` requires `mode: \"top\"` (CR 701.34)",
            ));
        }
        if ctx.schema_version < 6 {
            return Err(err("manifest_aura_version requires schema version 6+"));
        }
        require_exact_keys(
            "manifest_card",
            map,
            &["op", "mode", "player", "manifest_aura_version"],
        )?;
        if str_field(map, "op") != Some("manifest_card") {
            return Err(err(
                "manifest_card with `manifest_aura_version` requires `op: \"manifest_card\"`",
            ));
        }
        if str_field(map, "player") != Some("$controller") {
            return Err(err(
                "manifest_card with `manifest_aura_version` requires `player: \"$controller\"`",
            ));
        }
        if map.get("manifest_aura_version").and_then(Value::as_u64) != Some(1) {
            return Err(err(
                "manifest_card supports only `manifest_aura_version: 1`",
            ));
        }
        if !targets.is_empty() {
            return Err(err(format!(
                "manifest_card with `manifest_aura_version` expects 0 target requirements, got {}",
                targets.len()
            )));
        }
        if ctx.current_ability.is_some_and(|ability| ability.event == "permanent.enter.self")
            && !crate::lowering::bestow_granted::is_manifest_aura_source(ctx)
        {
            return Err(err("manifest Aura entry lacks its verified source and face-down precommit scope"));
        }
        return Ok(Operation::ManifestTopAttachSourceAsAura);
    }
    reject_manifest_riders(map)?;
    match str_field(map, "mode") {
        Some("dread") => return lower_manifest_dread(ctx, map, targets, derivatives),
        Some("death_counter_count") => {
            return Err(err(
                "manifest_card mode=\"death_counter_count\" is outside the closed Operation::ManifestTop contract (CR 701.34)",
            ));
        }
        Some(mode @ ("top_two" | "hand")) => {
            require_exact_keys("manifest_card", map, &["op","mode","player"])?;
            let ab = ctx.current_ability.ok_or_else(|| err("missing manifest source"))?;
            if ctx.schema_version < 6 || str_field(map,"op") != Some("manifest_card")
                || str_field(map,"player") != Some("$controller") || !targets.is_empty()
                || !ab.has_capability("keyword_action.manifest.card") || ab.effects.len()!=1
                || ab.effects[0].as_object()!=Some(map) || ab.target_schema.is_some()
            {
                return Err(err("invalid private manifest shape"));
            }
            return match mode {
                "hand" if ab.event=="activate" && ab.active_zone=="battlefield"
                    && ab.has_capability("keyword_action.manifest.current_controller_hand") => Ok(Operation::ManifestHand),
                "top_two" if ab.event=="resolve" && ab.active_zone=="stack"
                    && ab.has_capability("keyword_action.manifest.top_two") => Ok(Operation::ManifestTopTwo),
                _ => Err(err("unverified manifest scope")),
            };
        }
        Some("top") => {}
        _ => {
            return Err(err(
                "manifest requires `mode: \"top\"` for Operation::ManifestTop (CR 701.34)",
            ));
        }
    }
    if ctx.schema_version < 6 {
        return Err(err("manifest requires schema version 6+"));
    }
    require_exact_keys("manifest", map, &["op", "mode", "player"])?;
    if str_field(map, "player") != Some("$controller") {
        return Err(err("manifest requires `player: \"$controller\"`"));
    }
    if !targets.is_empty() {
        return Err(err(format!(
            "manifest expects 0 target requirements, got {}",
            targets.len()
        )));
    }
    Ok(Operation::ManifestTop)
}

/// Lower `manifest_dread` (CR 701.58 / CR 701.40b) into
/// [`Operation::ManifestDread`] after validating the closed controller carrier
/// shape (schema v6+, exact keys, `player == "$controller"`, 0 targets, no
/// riders).
pub(crate) fn lower_manifest_dread(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    validate_manifest_dread_carrier(ctx, map, targets)?;
    Ok(Operation::ManifestDread)
}

/// Cloak retains its ward-bearing face and exact private partition.
pub(crate) fn lower_cloak(
    ctx:&LoweringContext<'_>, map:&Map<String,Value>, targets:&[TargetRequirement], _derivatives:&mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if str_field(map,"op")!=Some("cloak_library_cards") {
        return Err(err("unsupported cloak instruction (CR 701.59)"));
    }
    require_exact_keys("cloak_library_cards",map,&["op","schema_version","player","form"])?;
    let ab = ctx.current_ability.ok_or_else(||err("missing cloak source"))?;
    if ctx.schema_version < 6 || map["schema_version"].as_u64()!=Some(1)
        || str_field(map,"player")!=Some("$controller") || !targets.is_empty()
        || !ab.has_capability("keyword_action.cloak.library")
    { return Err(err("invalid cloak envelope")); }
    match str_field(map,"form") {
        Some("top") if ab.event=="activate" && ab.active_zone=="battlefield" => Ok(Operation::CloakTop),
        Some("top_five_choose_two") if ab.event=="resolve" && ab.active_zone=="stack"
            && ab.has_capability("keyword_action.cloak.fixed_partition") => Ok(Operation::CloakTopFiveChooseTwo),
        _ => Err(err("unsupported cloak form")),
    }
}

#[cfg(test)]
mod tests {
    #[test]
    fn manifest_dread_successor_preserves_the_exact_printed_optional_return() {
        use crate::lowering::input::{CardProgram, CardRecord, FaceIR};
        use serde_json::json;
        let dread = json!({"op": "manifest_card", "mode": "dread", "player": "$controller"});
        let followup = json!({"op": "choose_own_graveyard_return", "player": "$controller",
            "selection": {"schema_version": 1, "types_any": [
                "artifact", "battle", "creature", "enchantment", "land", "planeswalker"
            ]}
        });
        let source = AbilityIR {
            face_id: Some("front".into()), event: "resolve".into(), active_zone: "stack".into(),
            capability_dependencies: vec![MANIFEST_CAPABILITY.into(), DREAD_CAPABILITY.into(),
                "zone.return.own_graveyard_choice".into()],
            effects: vec![dread, followup.clone()], ..Default::default()
        };
        let optional = |text: &str, cursor| {
            let record = CardRecord { layout: "normal".into(), ..Default::default() };
            let program = CardProgram { faces: vec![FaceIR {
                face_id: "front".into(), oracle_text: text.into(), ..Default::default()
            }], ..Default::default() };
            let ctx = LoweringContext::new(&record, &program, 6)
                .for_ability(&source).unwrap().for_instruction(cursor);
            let native = crate::lowering::instructions::zone_moves::graveyard_return::lower_choose_own_graveyard_return(
                &ctx, followup.as_object().unwrap(), &[], &mut Vec::new(),
            ).unwrap();
            matches!(native, Operation::ChooseGraveyardCardToZone { spec } if spec.optional)
        };
        let printed = "Manifest dread. (Reminder.)\nYou may return a permanent card from your graveyard to your hand.";
        assert!(optional(printed, 1));
        assert!(!optional(printed, 0));
        assert!(!optional("Manifest dread.\nReturn a permanent card from your graveyard to your hand.", 1));
    }

    #[test]
    fn manifest_dread_closure_requires_the_exact_native_mode_and_rider() {
        use _np_rules_native::game::artifacts::{ModeDefinition, TriggerEvent};
        use _np_rules_native::game::artifacts::cost::ModeId;
        use serde_json::json;
        let key = "witness:spell:front";
        let dread = json!({"op": "manifest_card", "mode": "dread", "player": "$controller"});
        let mut source = AbilityIR {
            key: key.into(),
            face_id: Some("front".into()),
            capability_dependencies: vec![MANIFEST_CAPABILITY.into(), DREAD_CAPABILITY.into()],
            target_schema: Some(json!({"modes": {
                "mode_1": {"effects": [{"op":"counter_stack_target","stack":"$target.0"}]},
                "mode_2": {"effects": [dread.clone()]}
            }})),
            ..Default::default()
        };
        let mut native = AbilityDefinition {
            id: key.into(), kind: AbilityKind::Spell, targets: vec![], instructions: vec![],
            costs: None, modes: vec![
                ModeDefinition {
                    id: ModeId(0), targets: vec![TargetRequirement::StackSpell {
                        exclude_self: true, predicate: None,
                    }], instructions: vec![Operation::CounterStackTarget {
                        target: 0, destination: _np_rules_native::game::artifacts::instruction::CounterTargetDestination::Graveyard,
                    }], target_groups: vec![], distinct_this_turn: false,
                },
                ModeDefinition {
                    id: ModeId(1), targets: vec![], instructions: vec![Operation::ManifestDread],
                    target_groups: vec![], distinct_this_turn: false,
                },
            ],
            mode_count: None, min_modes: None, max_modes: None, allow_repeat_modes: false,
            target_groups: vec![],
        };
        let check = |source: &AbilityIR, native: &AbilityDefinition, both: bool| {
            let mut expected = BTreeSet::from(["manifest".to_owned()]);
            if both { expected.insert("manifest dread".into()); }
            let mut actual = BTreeSet::new();
            reconcile_dread_keywords(6, &expected, std::slice::from_ref(source),
                [("front", std::slice::from_ref(native))], &mut actual);
            actual
        };
        assert_eq!(check(&source, &native, true), BTreeSet::from(["manifest".into(), "manifest dread".into()]));
        assert!(check(&source, &native, false).is_empty());
        let authored = source.target_schema.as_ref().unwrap()["modes"].clone();
        source.modes = vec![
            json!({"mode_id":"mode_1","definition":authored["mode_1"]}),
            json!({"mode_id":"mode_2","definition":authored["mode_2"]}),
        ];
        assert_eq!(check(&source, &native, true).len(), 2);
        source.modes[1]["mode_id"] = json!("mode_1");
        assert!(check(&source, &native, true).is_empty());
        source.modes[1]["mode_id"] = json!("mode_2");
        native.modes[1].targets.push(TargetRequirement::Creature);
        assert!(check(&source, &native, true).is_empty());
        native.modes[1].targets.clear();
        native.modes[1].id = ModeId(2);
        assert!(check(&source, &native, true).is_empty());
        native.modes[1].id = ModeId(1);
        native.modes.swap(0, 1);
        assert!(check(&source, &native, true).is_empty());
        source.modes.clear();
        native.modes.clear();
        native.instructions = vec![Operation::ManifestDread, Operation::ManifestDread];
        source.effects = vec![dread.clone()];
        assert!(check(&source, &native, true).is_empty());
        source.effects.push(dread.clone());
        assert_eq!(check(&source, &native, true).len(), 2);
        source.effects = vec![json!({"op": "manifest_card", "mode": "dread", "player": "$controller",
            "manifest_result_counters": {"count": 3, "schema_version": 1}})];
        source.event = "room.door_unlocked".into();
        source.capability_dependencies.push(COUNTERS_CAPABILITY.into());
        native.kind = AbilityKind::Triggered { event: TriggerEvent::SelfRoomUnlocked { door: Some(_np_rules_native::game::state::RoomDoor::Right) } };
        native.instructions = vec![Operation::ManifestDreadWithCounters { count: 3 }];
        assert_eq!(check(&source, &native, true).len(), 2);
        native.instructions = vec![Operation::ManifestDreadWithCounters { count: 1 }];
        assert!(check(&source, &native, true).is_empty());
    }

    use super::*;
    use crate::lowering::input::{AbilityIR, CardProgram, CardRecord, FaceIR};
    use serde_json::json;

    fn make_ctx_data(event: &str, zone: &str, effects: Vec<Value>) -> (CardRecord, CardProgram) {
        let ability = AbilityIR {
            key: "a1".to_string(),
            ability_id: "a1".to_string(),
            event: event.to_string(),
            active_zone: zone.to_string(),
            destination: (event == "resolve").then(|| "graveyard".to_string()),
            trust_level: "trusted".to_string(),
            capability_dependencies: Vec::new(),
            coverage: vec!["generated_oracle_ir".to_string()],
            effects,
            provenance: json!({ "face_id": "front" }),
            ..Default::default()
        };
        let type_line = if event == "resolve" {
            "Sorcery"
        } else {
            "Creature"
        }
        .to_string();
        let record = CardRecord {
            oracle_id: "card-manifest-test".to_string(),
            name: "Test Manifest Card".to_string(),
            layout: "normal".to_string(),
            type_line: type_line.clone(),
            mana_cost: Some("{2}{G}".to_string()),
            commander_legal: true,
            ..Default::default()
        };
        let face = FaceIR {
            face_id: "front".to_string(),
            name: "Test Manifest Card".to_string(),
            type_line,
            mana_cost: Some("{2}{G}".to_string()),
            oracle_text: String::new(),
            oracle_text_hash: None,
            power: None,
            toughness: None,
            loyalty: None,
            defense: None,
            colors: Vec::new(),
            color_indicator: None,
            keywords: Vec::new(),
            produced_mana: Vec::new(),
            layout: None,
            side: None,
        };
        let program = CardProgram {
            oracle_id: "card-manifest-test".to_string(),
            oracle_source_hash: "0".repeat(64),
            rulings_source_hash: "0".repeat(64),
            fingerprint: "0".repeat(64),
            trust_level: "trusted".to_string(),
            faces: vec![face],
            abilities: vec![ability],
            ..Default::default()
        };
        (record, program)
    }

    type Handler = fn(
        &LoweringContext<'_>,
        &Map<String, Value>,
        &[TargetRequirement],
        &mut Vec<TokenDefinition>,
    ) -> LoweringResult<Operation>;

    fn run_handler(
        handler: Handler,
        schema_version: u16,
        event: &str,
        zone: &str,
        effect: Value,
        targets: &[TargetRequirement],
    ) -> LoweringResult<Operation> {
        let (record, program) = make_ctx_data(event, zone, vec![effect.clone()]);
        let base = LoweringContext::new(&record, &program, schema_version);
        let ctx = base
            .for_ability(&program.abilities[0])
            .unwrap()
            .for_instruction(0);
        let map = effect.as_object().unwrap();
        let mut derivatives = Vec::new();
        handler(&ctx, map, targets, &mut derivatives)
    }

    #[test]
    fn face_down_modes_require_exact_authority_and_private_scope() {
        for (effect, event, zone, caps, expected) in [
            (json!({"op":"manifest_card","mode":"top_two","player":"$controller"}),"resolve","stack",
                vec!["keyword_action.manifest.card","keyword_action.manifest.top_two"],Operation::ManifestTopTwo),
            (json!({"op":"manifest_card","mode":"hand","player":"$controller"}),"activate","battlefield",
                vec!["keyword_action.manifest.card","keyword_action.manifest.current_controller_hand"],Operation::ManifestHand),
            (json!({"op":"cloak_library_cards","player":"$controller","form":"top","schema_version":1}),
                "activate","battlefield",vec!["keyword_action.cloak.library"],Operation::CloakTop),
            (json!({"op":"cloak_library_cards","player":"$controller","form":"top_five_choose_two","schema_version":1}),
                "resolve","stack",vec!["keyword_action.cloak.library","keyword_action.cloak.fixed_partition"],Operation::CloakTopFiveChooseTwo),
        ] {
            let (record,mut program)=make_ctx_data(event,zone,vec![effect.clone()]);
            let mut ab=program.abilities.remove(0);
            ab.capability_dependencies=caps.iter().map(|s| (*s).to_owned()).collect();
            let run=|ab:&AbilityIR, version| {
                let ctx=LoweringContext::new(&record,&program,version).for_ability(ab).unwrap().for_instruction(0);
                crate::lowering::instructions::lower_instruction(&ctx,&ab.effects[0],&[])
            };
            assert_eq!(run(&ab,6).unwrap(),expected);
            assert!(run(&ab,5).is_err());
            let mut foreign=ab.clone();
            foreign.effects[0]["player"]=json!("$opponent");
            assert!(run(&foreign,6).is_err());
            ab.capability_dependencies.clear();
            assert!(run(&ab,6).is_err());
        }
    }

    #[test]
    fn manifest_aura_entry_requires_face_down_precommit() {
        let payload = json!({
            "op": "manifest_card", "mode": "top", "player": "$controller",
            "manifest_aura_version": 1
        });
        let failure = run_handler(
            lower_manifest, 6, "permanent.enter.self", "battlefield", payload, &[],
        ).unwrap_err();
        assert!(failure.message.contains("verified source and face-down precommit"));
        let plain = json!({ "op": "manifest_card", "mode": "top", "player": "$controller" });
        assert_eq!(
            run_handler(lower_manifest, 6, "permanent.enter.self", "battlefield", plain, &[]).unwrap(),
            Operation::ManifestTop
        );
    }

    #[test]
    fn manifest_riders_require_their_exact_source_and_bound_amount() {
        let lower = |event, zone, raw:Value, version| {
            let (record, mut program) = make_ctx_data(event,zone,vec![raw.clone()]);
            program.abilities[0].capability_dependencies = vec![
                "keyword_action.manifest.card".into(),"keyword_action.manifest.result_counters".into(),
                "keyword_action.manifest_dread".into(),"keyword_action.manifest_dread.attach_equipment".into(),
                "quantity_expression.declared_effect_amount".into(),
            ];
            let ctx = LoweringContext::new(&record,&program,version).for_ability(&program.abilities[0]).unwrap();
            lower_manifest(&ctx,raw.as_object().unwrap(),&[],&mut vec![])
        };
        let mut dread = json!({"op":"manifest_card","player":"$controller",
            "mode":"dread","manifest_attachment_version":1});
        assert!(matches!(lower("permanent.enter.self","battlefield",dread.clone(),6).unwrap(),
            Operation::ManifestDreadAttachSource));
        assert!(lower("resolve","stack",dread.clone(),6).is_err());
        dread["extra"] = json!(true);
        assert!(lower("permanent.enter.self","battlefield",dread,6).is_err());
        let mut counters = json!({"op":"manifest_card","player":"$controller",
            "mode":"top","manifest_result_counters":{"schema_version":1,"count":2}});
        let op = lower("resolve","stack",counters.clone(),6).unwrap();
        assert_eq!(serde_json::from_slice::<Operation>(&serde_json::to_vec(&op).unwrap()).unwrap(),op);
        assert!(lower("resolve","stack",counters.clone(),5).is_err());
        counters["manifest_result_counters"]["count"] = json!(0);
        assert!(lower("resolve","stack",counters.clone(),6).is_err());
        counters["manifest_result_counters"]["count"] = json!({
            "kind":"cast_x_effect_amount","schema_version":1,"coefficient":1
        });
        assert!(lower("resolve","stack",counters,6).is_err());
    }

    #[test]
    fn manifest_top_v6_accepts_closed_controller_shape() {
        let res = run_handler(
            lower_manifest,
            6,
            "resolve",
            "stack",
            json!({ "op": "manifest_card", "mode": "top", "player": "$controller" }),
            &[],
        );
        assert_eq!(res.unwrap(), Operation::ManifestTop);

        // Triggered ability carrier also accepts plain ManifestTop.
        let trig = run_handler(
            lower_manifest,
            6,
            "creature.dies.self",
            "battlefield",
            json!({ "op": "manifest", "mode": "top", "player": "$controller" }),
            &[],
        );
        assert_eq!(trig.unwrap(), Operation::ManifestTop);
    }

    #[test]
    fn manifest_dread_validates_v6_and_lowers_closed_controller_carrier() {
        // Valid v6 controller dread carrier lowers to Operation::ManifestDread
        // (never downgraded to Operation::ManifestTop).
        for effect in [
            json!({ "op": "manifest_card", "mode": "dread", "player": "$controller" }),
            json!({ "op": "manifest", "mode": "dread", "player": "$controller" }),
        ] {
            let from_manifest =
                run_handler(lower_manifest, 6, "creature.dies.self", "battlefield", effect.clone(), &[])
                    .unwrap();
            let from_dread =
                run_handler(lower_manifest_dread, 6, "creature.dies.self", "battlefield", effect, &[])
                    .unwrap();
            assert_eq!(from_manifest, Operation::ManifestDread);
            assert_eq!(from_dread, Operation::ManifestDread);
        }

        // Schema v5 gate fires BEFORE the missing-variant error.
        let v5_err = run_handler(
            lower_manifest,
            5,
            "resolve",
            "stack",
            json!({ "op": "manifest_card", "mode": "dread", "player": "$controller" }),
            &[],
        )
        .unwrap_err();
        assert!(
            v5_err.message.contains("schema version 6+"),
            "expected v6 gate error, got: {}",
            v5_err.message
        );

        // Non-controller player must be rejected (no opponent library peek / hidden-info leak).
        for bad_player in [json!("$opponent"), json!("$target.0"), json!(null)] {
            let err = run_handler(
                lower_manifest,
                6,
                "resolve",
                "stack",
                json!({ "op": "manifest_card", "mode": "dread", "player": bad_player }),
                &[],
            )
            .unwrap_err();
            assert!(
                err.message.contains("player: \"$controller\""),
                "expected controller gate error, got: {}",
                err.message
            );
        }

        // Extra fields (including static choose_index injection and count) must fail closed.
        for bad_effect in [
            json!({ "op": "manifest_card", "mode": "dread", "player": "$controller", "choose_index": 0 }),
            json!({ "op": "manifest_card", "mode": "dread", "player": "$controller", "count": 2 }),
        ] {
            let err = run_handler(lower_manifest, 6, "resolve", "stack", bad_effect, &[]).unwrap_err();
            assert!(
                err.message.contains("unexpected fields"),
                "expected exact-keys error, got: {}",
                err.message
            );
        }

        // Non-empty targets must be rejected.
        let target_err = run_handler(
            lower_manifest,
            6,
            "resolve",
            "stack",
            json!({ "op": "manifest_card", "mode": "dread", "player": "$controller" }),
            &[TargetRequirement::Creature],
        )
        .unwrap_err();
        assert!(
            target_err.message.contains("0 target requirements"),
            "expected 0-target error, got: {}",
            target_err.message
        );

        // Bare op without mode/player and wrong mode both fail closed on lower_manifest_dread.
        assert!(
            run_handler(
                lower_manifest_dread,
                6,
                "resolve",
                "stack",
                json!({ "op": "manifest_dread" }),
                &[],
            )
            .unwrap_err()
            .message
            .contains("unexpected fields")
        );
        assert!(
            run_handler(
                lower_manifest_dread,
                6,
                "resolve",
                "stack",
                json!({ "op": "manifest_card", "mode": "top", "player": "$controller" }),
                &[],
            )
            .unwrap_err()
            .message
            .contains("mode: \"dread\"")
        );
    }

    #[test]
    fn manifest_dread_riders_and_cloak_fail_closed() {
        for (effect, expected) in [
            (
                json!({ "op": "manifest_card", "mode": "dread", "player": "$controller", "manifest_attachment_version": 1 }),
                "manifest_attachment_version",
            ),
            (
                json!({ "op": "manifest_card", "mode": "dread", "player": "$controller", "manifest_aura_version": 1 }),
                "manifest_aura_version",
            ),
            (
                json!({ "op": "manifest_card", "mode": "dread", "player": "$controller", "manifest_result_counters": { "schema_version": 1, "count": 1 } }),
                "manifest_result_counters",
            ),
            (
                json!({ "op": "manifest_card", "mode": "death_counter_count", "player": "$controller", "count": "$context.death_counter_total" }),
                "death_counter_count",
            ),
        ] {
            let err = run_handler(lower_manifest, 6, "resolve", "stack", effect, &[]).unwrap_err();
            assert!(
                err.message.contains(expected),
                "expected `{expected}` error, got: {}",
                err.message
            );
        }

        let cloak_err = run_handler(
            lower_cloak,
            6,
            "resolve",
            "stack",
            json!({ "op": "cloak" }),
            &[],
        )
        .unwrap_err();
        assert!(cloak_err.message.contains("CR 701.59"));
    }
}
