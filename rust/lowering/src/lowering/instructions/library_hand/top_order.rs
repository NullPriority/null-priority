//! Library top-order, scry, surveil, shuffle, and shared library-event helpers
//! extracted verbatim from w9_scry_surveil_mill.rs.

use serde_json::{Map, Value};

use _np_rules_native::game::artifacts::instruction::{Operation, RecipientRef};
use _np_rules_native::game::artifacts::recipient::OptionalControlled;
use _np_rules_native::game::artifacts::{
    LibraryInstruction, LibrarySelection, TokenDefinition,
};
use _np_rules_native::game::artifacts::action_targets::TargetRequirement;

use crate::lowering::context::{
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

pub(crate) fn as_positive_u16(value: &Value) -> Option<u16> {
    as_u16(value).filter(|&n| n > 0)
}

pub(crate) fn require_exact_keys(map: &Map<String, Value>, keys: &[&str], op: &str) -> LoweringResult<()> {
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
) -> LoweringResult<&'a crate::lowering::input::AbilityIR> {
    ctx.current_ability
        .ok_or_else(|| err(format!("`{op}` requires an active ability context")))
}

pub(crate) fn require_library_event_zone(ctx: &LoweringContext<'_>, op: &str) -> LoweringResult<()> {
    let ab = require_ability(ctx, op)?;
    if LIBRARY_EVENTS.contains(&(ab.event.as_str(), ab.active_zone.as_str()))
        || is_admitted_saga_chapter_event(&ab.event, &ab.active_zone)
    {
        Ok(())
    } else {
        Err(err(format!(
            "`{op}` event/zone ({}, {}) is not admitted",
            ab.event, ab.active_zone
        )))
    }
}

pub(crate) fn parse_count_or_dynamic_gap(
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
pub(crate) fn lower_scry(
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
pub(crate) fn lower_surveil(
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
pub(crate) fn lower_order_library_top(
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
pub(crate) fn lower_shuffle_controller_library(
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
pub(crate) fn lower_shuffle(
    _ctx: &LoweringContext<'_>,
    _map: &Map<String, Value>,
    _targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    Err(err(
        "opcode `shuffle` has no corpus occurrences; use `shuffle_controller_library` or `shuffle_into_library`",
    ))
}

/// Fail-closed schema-v6 validator for `choose_owner_library_position`.
///
/// NOTE: `Operation::ChooseOption { player: RecipientRef::TargetOwner { slot },
/// target: Some(slot), options: [[MoveToOwnerLibrary Top], [MoveToOwnerLibrary
/// Bottom]] }` already exists in `rules-runtime`, but is blocked from emission
/// here by cross-file hooks outside this edit window:
/// - `batch::bound_player` (`batch.rs:669`) and `bindings::recipient_players`
///   (`bindings.rs:374`) resolve `RecipientRef::TargetOwner` only via
///   `prior_zone_target` instead of live bound object owner when unmoved.
/// - The lowering dispatcher does not yet route `choose_owner_library_position`
///   to this function.
/// - Existing unit tests in `discard_draw_hand.rs:370` and `selection.rs:1762`
///   assert this fail-closed error text.
pub(crate) fn lower_choose_owner_library_position(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    _targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    let spec =
        crate::lowering::instructions::library_hand::selection_lib_impulsive::parse_choose_owner_library_position(map, ctx.schema_version)?;
    Err(err(format!(
        "opcode `choose_owner_library_position` (card `{}`, owner index {}) is unrepresented: Operation::MoveToOwnerLibrary requires a fixed LibraryPosition",
        spec.card, spec.player.index
    )))
}

/// Fail-closed stub for `look_at_top` (0 exact corpus occurrences).
pub(crate) fn lower_look_at_top(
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
pub(super) mod tests {
    use super::*;
    use crate::lowering::input::{AbilityIR, CardProgram, CardRecord, FaceIR};
    use serde_json::json;

    pub(crate) fn make_ctx_data(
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
}
