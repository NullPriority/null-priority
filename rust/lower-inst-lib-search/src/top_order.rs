//! Library top-order, scry, surveil, shuffle, and shared library-event helpers
//! extracted verbatim from w9_scry_surveil_mill.rs.

#[allow(unused_imports)]
use np_card_program::OperationValidateExt;
use serde_json::{Map, Value};

use np_card_program::artifacts::instruction::{Operation, RecipientRef};
use np_card_program::artifacts::recipient::OptionalControlled;
use np_card_program::artifacts::{
    LibraryInstruction, LibrarySelection, TokenDefinition,
};
use np_card_program::artifacts::action_targets::TargetRequirement;
use np_game_types::object::LibraryPosition;

use np_lowering_input::context::{
    LoweringContext, LoweringResult, as_u16, err, exact_keys, is_spell_source, str_field,
};

const LIBRARY_EVENTS: &[(&str, &str)] = &[
    ("resolve", "stack"),
    ("activate", "battlefield"),
    ("activate", "hand"),
    ("activate", "graveyard"),
    ("permanent.enter.self", "battlefield"),
    ("permanent.enter", "battlefield"),
    ("creature.enter", "battlefield"),
    ("artifact.enter", "battlefield"),
    ("land.enter", "battlefield"),
    ("creature.attacks", "battlefield"),
    ("creature.blocks", "battlefield"),
    ("creature.becomes_blocked", "battlefield"),
    ("creature.dies.self", "battlefield"),
    ("creature.dies", "battlefield"),
    ("permanent.graveyard.self", "battlefield"),
    ("permanent.graveyard", "battlefield"),
    ("permanent.leave.self", "battlefield"),
    ("permanent.leave", "battlefield"),
    ("permanent.tap", "battlefield"),
    ("permanent.sacrificed", "battlefield"),
    ("permanent.turned_face_up", "battlefield"),
    ("creature.exploits.self", "battlefield"),
    ("damage.dealt.self", "battlefield"),
    ("damage.dealt", "battlefield"),
    ("damage.received", "battlefield"),
    ("combat.damage.received", "battlefield"),
    ("object.became_target", "battlefield"),
    ("step.begin", "battlefield"),
    ("spell.cast", "battlefield"),
    ("spell.cast_or_copy", "battlefield"),
    ("card.drawn", "battlefield"),
    ("card.second_draw", "battlefield"),
    ("card.discarded", "battlefield"),
    ("card.leave_graveyard", "battlefield"),
    ("card.cycled.self", "hand"),
    ("counter.put", "battlefield"),
    ("counter.removed", "battlefield"),
    ("life.gained", "battlefield"),
    ("life.first_gain", "battlefield"),
    ("life.lost", "battlefield"),
];

fn is_admitted_saga_chapter_event(event: &str, zone: &str) -> bool {
    if zone != "battlefield" {
        return false;
    }
    let Some(suffix) = event.strip_prefix("saga.chapter.") else {
        return false;
    };
    !suffix.is_empty()
        && !suffix.starts_with('0')
        && suffix.bytes().all(|b| b.is_ascii_digit())
        && suffix.parse::<u8>().is_ok_and(|n| n > 0)
}

pub fn as_positive_u16(value: &Value) -> Option<u16> {
    as_u16(value).filter(|&n| n > 0)
}

pub fn require_exact_keys(map: &Map<String, Value>, keys: &[&str], op: &str) -> LoweringResult<()> {
    for key in map.keys() {
        if !keys.contains(&key.as_str()) {
            return Err(err(format!(
                "`{op}` contains unexpected instruction field `{key}`"
            )));
        }
    }
    for &key in keys {
        if !map.contains_key(key) {
            return Err(err(format!("`{op}` is missing required field `{key}`")));
        }
    }
    Ok(())
}

fn require_ability<'a>(
    ctx: &'a LoweringContext<'_>,
    op: &str,
) -> LoweringResult<&'a np_lowering_input::input::AbilityIR> {
    ctx.current_ability
        .ok_or_else(|| err(format!("`{op}` requires an active ability context")))
}

pub fn require_library_event_zone(ctx: &LoweringContext<'_>, op: &str) -> LoweringResult<()> {
    let ab = require_ability(ctx, op)?;
    if LIBRARY_EVENTS.contains(&(ab.event.as_str(), ab.active_zone.as_str()))
        || is_admitted_saga_chapter_event(&ab.event, &ab.active_zone)
        || (op == "mill" && ab.has_capability("zone.mill.fixed")
            && np_lower_triggers::tap_mana::is_self_tap_transition(ctx.schema_version, ab, false))
        || np_lower_layouts::layouts_extra::has_checked_room_unlock(ctx)
    {
        Ok(())
    } else {
        Err(err(format!(
            "`{op}` event/zone ({}, {}) is not admitted",
            ab.event, ab.active_zone
        )))
    }
}

pub fn parse_count_or_dynamic_gap(
    map: &Map<String, Value>,
    op: &str,
    variant: &str,
) -> LoweringResult<u16> {
    let raw = map
        .get("count")
        .ok_or_else(|| err(format!("`{op}` is missing required field `count`")))?;
    if raw.is_object() {
        let kind = raw.get("kind").and_then(Value::as_str).unwrap_or("unknown");
        return Err(err(format!(
            "`{op}` dynamic count (`{kind}`) is unrepresented: `{variant}` has a fixed u16 count"
        )));
    }
    if let Some(expr) = raw.as_str().filter(|s| s.starts_with('$')) {
        return Err(err(format!(
            "`{op}` dynamic count (`{expr}`) is unrepresented: `{variant}` has a fixed u16 count"
        )));
    }
    as_positive_u16(raw).ok_or_else(|| err(format!("{op} count must be a positive u16")))
}

/// Lower `scry` to [`Operation::Library`] with [`LibraryInstruction::Scry`].
///
/// Admits all standard battlefield/stack library events and preserves
/// multi-clause spell targets (`_targets` is intentionally unrestricted because
/// scry always acts on `$controller`).
pub fn lower_scry(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    _targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 4 {
        return Err(err("scry requires schema version 4+"));
    }
    require_library_event_zone(ctx, "scry")?;
    require_exact_keys(map, &["op", "player", "count"], "scry")?;
    if str_field(map, "player") != Some("$controller") {
        return Err(err("scry requires `$controller`"));
    }
    let count = parse_count_or_dynamic_gap(map, "scry", "LibraryInstruction::Scry")?;
    Ok(Operation::Library {
        instruction: LibraryInstruction::Scry { count },
    })
}

/// Lower `surveil` to [`LibraryInstruction::Surveil`], optionally wrapped in
/// [`Operation::OptionalControlled`] when `optional: true`.
///
/// Does not require `targets.is_empty()` for controller-scoped surveil so
/// targeted spells like *Deadly Visit* ("Destroy target creature. Surveil 2.")
/// lower cleanly.
pub fn lower_surveil(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    _targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 4 {
        return Err(err("surveil requires schema version 4+"));
    }
    require_library_event_zone(ctx, "surveil")?;
    if !ctx.has_capability("library.surveil.fixed_controller") {
        return Err(err(
            "surveil lacks library.surveil.fixed_controller capability",
        ));
    }
    if map.contains_key("surveil_return_version")
        || map.contains_key("surveil_noncreature_nonland_return_version")
    {
        return Err(err(
            "surveil with return-to-hand followup is unrepresented on LibraryInstruction::Surveil",
        ));
    }
    let count = parse_count_or_dynamic_gap(map, "surveil", "LibraryInstruction::Surveil")?;
    if str_field(map, "player") != Some("$controller") {
        return Err(err(
            "surveil shape or target binding is outside the closed LibraryInstruction contract",
        ));
    }
    if exact_keys(map, &["op", "player", "count"]) {
        return Ok(Operation::Library {
            instruction: LibraryInstruction::Surveil { count },
        });
    }
    if exact_keys(map, &["op", "player", "count", "optional"])
        && map.get("optional").and_then(Value::as_bool) == Some(true)
    {
        return Ok(Operation::OptionalControlled {
            optional: OptionalControlled {
                actor: RecipientRef::Controller,
                body: vec![Operation::Library {
                    instruction: LibraryInstruction::Surveil { count },
                }],
            },
        });
    }
    Err(err(
        "surveil shape or target binding is outside the closed LibraryInstruction contract",
    ))
}

/// Lower `order_library_top` to [`LibrarySelection::OrderTop`].
///
/// Widens beyond spell-only index 0 to all admitted library events with
/// `$controller` (*Sensei's Divining Top*, ETB/activated reorder effects).
/// In schema v6, controller-scoped reorder does not require `targets.is_empty()`
/// so targeted multi-clause spells like *Discombobulate* lower cleanly.
pub fn lower_order_library_top(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 5 {
        return Err(err("order_library_top requires an untargeted V5+ ability"));
    }
    if ctx.schema_version >= 6 {
        require_library_event_zone(ctx, "order_library_top")?;
    } else if !targets.is_empty() || !is_spell_source(ctx) {
        return Err(err(
            "order_library_top requires an untargeted V5+ resolving spell",
        ));
    }
    if map.contains_key("paid_private_top_cycle") {
        return Err(err(
            "order_library_top `paid_private_top_cycle` is unrepresented on LibrarySelection::OrderTop",
        ));
    }
    if map.contains_key("announced_top_order") {
        return Err(err(
            "order_library_top `announced_top_order` dynamic count is unrepresented on LibrarySelection::OrderTop",
        ));
    }
    require_exact_keys(map, &["op", "player", "count"], "order_library_top")?;
    if str_field(map, "player") != Some("$controller") {
        return Err(err("order_library_top requires `$controller`"));
    }
    let count = parse_count_or_dynamic_gap(map, "order_library_top", "LibrarySelection::OrderTop")?;
    if ctx.schema_version < 6 && count != 3 {
        return Err(err(
            "order_library_top count other than 3 requires schema version 6+",
        ));
    }
    Ok(Operation::Library {
        instruction: LibraryInstruction::Selection {
            selection: LibrarySelection::OrderTop { count },
        },
    })
}

/// Lower `shuffle_controller_library` to [`LibraryInstruction::Shuffle`].
///
/// Widens beyond spell-only index 1 to all admitted library events with
/// `$controller` (*Madblind Mountain*, etc.). Fails closed on targeted shuffles.
pub fn lower_shuffle_controller_library(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 5 {
        return Err(err("shuffle_controller_library requires schema version 5+"));
    }
    if ctx.schema_version >= 6 {
        require_library_event_zone(ctx, "shuffle_controller_library")?;
    } else if !is_spell_source(ctx) {
        return Err(err(
            "shuffle_controller_library requires an untargeted V5+ resolving spell",
        ));
    }
    if map.contains_key("target_library_shuffle_version")
        || str_field(map, "player") == Some("$target.0")
    {
        return Err(err(
            "targeted library shuffle is unrepresented: LibraryInstruction::Shuffle only shuffles controller's library",
        ));
    }
    if !targets.is_empty() {
        return Err(err("shuffle_controller_library must be untargeted"));
    }
    require_exact_keys(map, &["op", "player"], "shuffle_controller_library")?;
    if str_field(map, "player") != Some("$controller") {
        return Err(err("shuffle_controller_library requires `$controller`"));
    }
    Ok(Operation::Library {
        instruction: LibraryInstruction::Shuffle,
    })
}

// ============================================================================
// Fail-closed gap stubs (no canonical LibraryInstruction / LibrarySelection)
// ============================================================================

/// Fail-closed stub for bare `shuffle` opcode (0 corpus occurrences).
pub fn lower_shuffle(
    _ctx: &LoweringContext<'_>,
    _map: &Map<String, Value>,
    _targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    Err(err(
        "opcode `shuffle` has no corpus occurrences; use `shuffle_controller_library` or `shuffle_into_library`",
    ))
}

/// Lower schema-v6 `choose_owner_library_position` to an interactive
/// [`Operation::ChooseOption`] for [`RecipientRef::TargetOwner`] offering
/// [`Operation::MoveToOwnerLibrary`] with [`LibraryPosition::Top`] or
/// [`LibraryPosition::Bottom`].
pub fn lower_choose_owner_library_position(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    _targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
    parse_choose_owner_library_position_slot: &dyn Fn(&Map<String, Value>, u16) -> LoweringResult<usize>,
) -> LoweringResult<Operation> {
    let owner_index = parse_choose_owner_library_position_slot(map, ctx.schema_version)?;
    let slot = u8::try_from(owner_index).map_err(|_| {
        err(format!(
            "opcode `choose_owner_library_position` owner index {owner_index} exceeds u8 target slot range"
        ))
    })?;
    let op = Operation::ChooseOption {
        player: RecipientRef::TargetOwner { slot },
        target: Some(0),
        options: vec![
            vec![Operation::MoveToOwnerLibrary {
                target: 0,
                position: LibraryPosition::Top,
            }],
            vec![Operation::MoveToOwnerLibrary {
                target: 0,
                position: LibraryPosition::Bottom,
            }],
        ],
    };
    op.validate().map_err(|validation_err| {
        err(format!(
            "opcode `choose_owner_library_position` produced invalid ChooseOption: {validation_err:?}"
        ))
    })?;
    Ok(op)
}

/// Fail-closed stub for `look_at_top` (0 exact corpus occurrences).
pub fn lower_look_at_top(
    _ctx: &LoweringContext<'_>,
    _map: &Map<String, Value>,
    _targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    Err(err(
        "opcode `look_at_top` is unrepresented: only LibrarySelection::OrderTop and TopFilteredToHandAndRest exist",
    ))
}

// ============================================================================
// Unit tests
// ============================================================================

#[cfg(test)]
pub mod tests {
    use super::*;
    use np_lowering_input::input::{AbilityIR, CardProgram, CardRecord, FaceIR};
    use serde_json::json;

    fn test_parse_choose_owner_library_position_slot(
        map: &Map<String, Value>,
        schema_version: u16,
    ) -> LoweringResult<usize> {
        if schema_version < 6 {
            return Err(err("choose_owner_library_position requires schema version 6+"));
        }
        if str_field(map, "card") != Some("$target.0") {
            return Err(err("choose_owner_library_position.card must be $target.0"));
        }
        let player = map
            .get("player")
            .and_then(Value::as_object)
            .ok_or_else(|| err("choose_owner_library_position.player must be an object"))?;
        if str_field(player, "kind") != Some("target_owner_information") {
            return Err(err(
                "choose_owner_library_position.player.kind must be target_owner_information",
            ));
        }
        let index = player
            .get("index")
            .and_then(Value::as_u64)
            .ok_or_else(|| err("choose_owner_library_position.player.index must be an integer"))?;
        Ok(index as usize)
    }

    fn lower_choose_owner_library_position(
        ctx: &LoweringContext<'_>,
        map: &Map<String, Value>,
        targets: &[TargetRequirement],
        derivatives: &mut Vec<TokenDefinition>,
    ) -> LoweringResult<Operation> {
        super::lower_choose_owner_library_position(
            ctx,
            map,
            targets,
            derivatives,
            &test_parse_choose_owner_library_position_slot,
        )
    }

    pub fn make_ctx_data(
        event: &str,
        zone: &str,
        caps: Vec<&str>,
        effects: Vec<Value>,
    ) -> (CardRecord, CardProgram) {
        let ability = AbilityIR {
            key: format!("card-1:{event}:front:n1"),
            ability_id: format!("card-1:{event}:front:n1"),
            face_id: Some("front".to_string()),
            event: event.to_string(),
            active_zone: zone.to_string(),
            destination: (event == "resolve").then(|| "graveyard".to_string()),
            trust_level: "trusted".to_string(),
            capability_dependencies: caps.into_iter().map(str::to_string).collect(),
            coverage: vec!["generated_oracle_ir".to_string()],
            effects,
            provenance: json!({ "face_id": "front" }),
            ..Default::default()
        };
        let record = CardRecord {
            oracle_id: "card-1".to_string(),
            name: "Test Card".to_string(),
            layout: "normal".to_string(),
            type_line: if event == "resolve" {
                "Sorcery"
            } else {
                "Creature"
            }
            .to_string(),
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

    #[test]
    fn scry_widens_events_and_rejects_dynamic_count() {
        let eff = json!({ "op": "scry", "player": "$controller", "count": 1 });
        let (rec, prog) = make_ctx_data(
            "permanent.enter.self",
            "battlefield",
            vec!["library.scry.fixed_controller"],
            vec![eff.clone()],
        );
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        let mut derivs = Vec::new();
        assert_eq!(
            lower_scry(&ctx, eff.as_object().unwrap(), &[], &mut derivs).unwrap(),
            Operation::Library {
                instruction: LibraryInstruction::Scry { count: 1 },
            }
        );

        let dyn_eff = json!({
            "op": "scry",
            "player": "$controller",
            "count": { "kind": "public_query_effect_amount" }
        });
        assert!(
            lower_scry(&ctx, dyn_eff.as_object().unwrap(), &[], &mut derivs)
                .unwrap_err()
                .message
                .contains("dynamic count")
        );
    }

    #[test]
    fn surveil_allows_targeted_multi_clause_spells_and_optional_flag() {
        let eff = json!({ "op": "surveil", "player": "$controller", "count": 2 });
        let (rec, prog) = make_ctx_data(
            "resolve",
            "stack",
            vec!["library.surveil.fixed_controller"],
            vec![eff.clone()],
        );
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        let mut derivs = Vec::new();
        assert_eq!(
            lower_surveil(
                &ctx,
                eff.as_object().unwrap(),
                &[TargetRequirement::Creature],
                &mut derivs,
            )
            .unwrap(),
            Operation::Library {
                instruction: LibraryInstruction::Surveil { count: 2 },
            }
        );

        let opt = json!({ "op": "surveil", "player": "$controller", "count": 1, "optional": true });
        assert_eq!(
            lower_surveil(&ctx, opt.as_object().unwrap(), &[], &mut derivs).unwrap(),
            Operation::OptionalControlled {
                optional: OptionalControlled {
                    actor: RecipientRef::Controller,
                    body: vec![Operation::Library {
                        instruction: LibraryInstruction::Surveil { count: 1 },
                    }],
                },
            }
        );

        let ret = json!({
            "op": "surveil",
            "player": "$controller",
            "count": 4,
            "surveil_return_version": 1
        });
        assert!(lower_surveil(&ctx, ret.as_object().unwrap(), &[], &mut derivs).is_err());
    }

    #[test]
    fn saga_chapter_and_extended_events_admit_library_ops_and_reject_malformed_chapters() {
        let scry_eff = json!({ "op": "scry", "player": "$controller", "count": 2 });
        let mut derivs = Vec::new();
        for event in [
            "saga.chapter.1",
            "saga.chapter.2",
            "artifact.enter",
            "card.discarded",
            "permanent.graveyard.self",
        ] {
            let (rec, prog) = make_ctx_data(
                event,
                "battlefield",
                vec!["library.scry.fixed_controller"],
                vec![scry_eff.clone()],
            );
            let base = LoweringContext::new(&rec, &prog, 6);
            let ctx = base
                .for_ability(&prog.abilities[0])
                .unwrap()
                .for_instruction(0);
            assert_eq!(
                lower_scry(&ctx, scry_eff.as_object().unwrap(), &[], &mut derivs).unwrap(),
                Operation::Library {
                    instruction: LibraryInstruction::Scry { count: 2 },
                },
                "expected event {event} to be admitted"
            );
        }

        for bad_event in ["saga.chapter.1_2", "saga.chapter.0", "saga.chapter.01"] {
            let (rec, prog) = make_ctx_data(
                bad_event,
                "battlefield",
                vec!["library.scry.fixed_controller"],
                vec![scry_eff.clone()],
            );
            let base = LoweringContext::new(&rec, &prog, 6);
            let ctx = base
                .for_ability(&prog.abilities[0])
                .unwrap()
                .for_instruction(0);
            assert!(
                lower_scry(&ctx, scry_eff.as_object().unwrap(), &[], &mut derivs).is_err(),
                "expected malformed event {bad_event} to be rejected"
            );
        }
    }

    #[test]
    fn choose_owner_library_position_rejects_controller_kind_and_wrong_card_binding() {
        let valid = json!({
            "op": "choose_owner_library_position",
            "schema_version": 1,
            "card": "$target.0",
            "player": {
                "schema_version": 1,
                "kind": "target_owner_information",
                "index": 0
            }
        });
        let (rec, prog) = make_ctx_data("resolve", "stack", vec![], vec![valid.clone()]);
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        let mut derivs = Vec::new();

        let bad_kind = json!({
            "op": "choose_owner_library_position",
            "schema_version": 1,
            "card": "$target.0",
            "player": {
                "schema_version": 1,
                "kind": "target_controller_information",
                "index": 0
            }
        });
        let err = lower_choose_owner_library_position(
            &ctx,
            bad_kind.as_object().unwrap(),
            &[],
            &mut derivs,
        )
        .expect_err("must reject controller-kind owner reference");
        assert!(err.message.contains("target_owner_information"));

        let bad_card = json!({
            "op": "choose_owner_library_position",
            "schema_version": 1,
            "card": "$target.1",
            "player": {
                "schema_version": 1,
                "kind": "target_owner_information",
                "index": 0
            }
        });
        let err = lower_choose_owner_library_position(
            &ctx,
            bad_card.as_object().unwrap(),
            &[],
            &mut derivs,
        )
        .expect_err("must reject non-$target.0 card binding");
        assert!(err.message.contains("$target.0"));
    }

    #[test]
    fn choose_owner_library_position_lowers_to_validated_choose_option() {
        let valid = json!({
            "op": "choose_owner_library_position",
            "schema_version": 1,
            "card": "$target.0",
            "player": {
                "schema_version": 1,
                "kind": "target_owner_information",
                "index": 0
            }
        });
        let (rec, prog) = make_ctx_data("resolve", "stack", vec![], vec![valid.clone()]);
        let base_v5 = LoweringContext::new(&rec, &prog, 5);
        let ctx_v5 = base_v5
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        let base_v6 = LoweringContext::new(&rec, &prog, 6);
        let ctx_v6 = base_v6
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        let mut derivs = Vec::new();

        assert!(
            lower_choose_owner_library_position(
                &ctx_v5,
                valid.as_object().unwrap(),
                &[],
                &mut derivs,
            )
            .is_err()
        );

        let op = lower_choose_owner_library_position(
            &ctx_v6,
            valid.as_object().unwrap(),
            &[],
            &mut derivs,
        )
        .expect("canonical choose_owner_library_position should lower in v6");
        assert!(op.validate().is_ok());
        assert_eq!(
            op,
            Operation::ChooseOption {
                player: RecipientRef::TargetOwner { slot: 0 },
                target: Some(0),
                options: vec![
                    vec![Operation::MoveToOwnerLibrary {
                        target: 0,
                        position: LibraryPosition::Top,
                    }],
                    vec![Operation::MoveToOwnerLibrary {
                        target: 0,
                        position: LibraryPosition::Bottom,
                    }],
                ],
            }
        );
    }
}
