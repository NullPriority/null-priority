//! Shared allow-lists, strict field/key validation helpers, and fail-closed
//! `support` lowering for counter/token instruction submodules.

use serde_json::{Map, Value};

use _np_rules_native::game::artifacts::TokenDefinition;
use _np_rules_native::game::artifacts::action_targets::TargetRequirement;
use _np_rules_native::game::artifacts::instruction::Operation;
use _np_rules_native::game::state::Zone;

use crate::lowering::context::{LoweringContext, LoweringResult, err, str_field};
use crate::lowering::input::AbilityIR;
#[cfg(test)]
use crate::lowering::input::{CardProgram, CardRecord, FaceIR};
#[cfg(test)]
use serde_json::json;
use crate::lowering::targets::is_permanent_target_list;

// ============================================================================
// Event / zone allow-lists
// ============================================================================

pub(crate) const SOURCE_COUNTER_EVENTS: &[(&str, &str)] = &[
    ("activate", "battlefield"),
    ("permanent.enter.self", "battlefield"),
    ("permanent.enter", "battlefield"),
    ("creature.enter", "battlefield"),
    ("artifact.enter", "battlefield"),
    ("land.enter", "battlefield"),
    ("creature.dies", "battlefield"),
    ("creature.dies.self", "battlefield"),
    ("permanent.leave", "battlefield"),
    ("permanent.leave.self", "battlefield"),
    ("permanent.tap", "battlefield"),
    ("permanent.sacrificed", "battlefield"),
    ("creature.attacks", "battlefield"),
    ("creature.blocks", "battlefield"),
    ("combat.damage.received", "battlefield"),
    ("step.begin", "battlefield"),
    ("spell.cast", "battlefield"),
    ("card.drawn", "battlefield"),
    ("card.second_draw", "battlefield"),
    ("card.discarded", "battlefield"),
    ("life.gained", "battlefield"),
    ("life.lost", "battlefield"),
    ("life.change", "battlefield"),
    ("life.first_gain", "battlefield"),
    ("counter.placed", "battlefield"),
    ("counter.added", "battlefield"),
];

pub(crate) const BATCH_TARGET_COUNTER_EVENTS: &[(&str, &str)] = &[
    ("activate", "battlefield"),
    ("activate", "graveyard"),
    ("activate", "hand"),
    ("permanent.enter.self", "battlefield"),
    ("permanent.enter", "battlefield"),
    ("creature.enter", "battlefield"),
    ("artifact.enter", "battlefield"),
    ("land.enter", "battlefield"),
    ("creature.dies", "battlefield"),
    ("creature.dies.self", "battlefield"),
    ("permanent.leave", "battlefield"),
    ("permanent.leave.self", "battlefield"),
    ("permanent.tap", "battlefield"),
    ("permanent.sacrificed", "battlefield"),
    ("creature.attacks", "battlefield"),
    ("creature.blocks", "battlefield"),
    ("combat.damage.received", "battlefield"),
    ("step.begin", "battlefield"),
    ("spell.cast", "battlefield"),
    ("spell.cast", "stack"),
    ("card.drawn", "battlefield"),
    ("card.second_draw", "battlefield"),
    ("card.discarded", "battlefield"),
    ("life.gained", "battlefield"),
    ("life.lost", "battlefield"),
    ("life.change", "battlefield"),
    ("life.first_gain", "battlefield"),
    ("counter.placed", "battlefield"),
    ("counter.added", "battlefield"),
    ("resolve", "stack"),
];

pub(crate) fn is_single_saga_chapter_event(event: &str) -> bool {
    event
        .strip_prefix("saga.chapter.")
        .and_then(|suffix| {
            if suffix.is_empty()
                || suffix.starts_with('0')
                || !suffix.bytes().all(|b| b.is_ascii_digit())
            {
                return None;
            }
            suffix.parse::<u8>().ok().filter(|n| *n > 0)
        })
        .is_some()
}

pub(crate) fn is_admitted_batch_target_event(event: &str, active_zone: &str) -> bool {
    BATCH_TARGET_COUNTER_EVENTS.contains(&(event, active_zone))
        || (active_zone == "battlefield" && is_single_saga_chapter_event(event))
}

pub(crate) fn is_permanent_target_req(req: &TargetRequirement) -> bool {
    is_permanent_target_list(std::slice::from_ref(req))
        || matches!(
            req,
            TargetRequirement::ObjectAlternatives { predicates }
                if !predicates.is_empty()
                    && predicates.iter().all(|p| p.zones == [Zone::Battlefield])
        )
}

pub(crate) fn require_allowed_keys(map: &Map<String, Value>, allowed: &[&str]) -> LoweringResult<()> {
    for key in map.keys() {
        if !allowed.contains(&key.as_str()) {
            return Err(err(format!("unexpected instruction field `{key}`")));
        }
    }
    Ok(())
}

pub(crate) fn parse_permanent_ref_slot(
    op_label: &str,
    reference: &str,
    targets: &[TargetRequirement],
) -> LoweringResult<Option<u8>> {
    match reference {
        "$source" | "$source.zone_object" => Ok(None),
        other => {
            let slot_str = other.strip_prefix("$target.").ok_or_else(|| {
                err(format!(
                    "{op_label} has unsupported object reference `{other}`"
                ))
            })?;
            let slot = slot_str.parse::<u8>().map_err(|_| {
                err(format!(
                    "{op_label} has invalid target slot reference `{other}`"
                ))
            })?;
            let req = targets.get(usize::from(slot)).ok_or_else(|| {
                err(format!(
                    "{op_label} `{other}` requires a permanent target slot at index {slot}"
                ))
            })?;
            if !is_permanent_target_req(req) {
                return Err(err(format!(
                    "{op_label} `{other}` requires a permanent target slot at index {slot}"
                )));
            }
            Ok(Some(slot))
        }
    }
}

/// Fail-closed handler for `support` (0 standalone corpus nodes).
///
/// Corpus encodes CR 701.35 *support N* as `place_counters_on_targets` with
/// `target_schema.support_source_context: "permanent"` and `up_to: N`.
///
/// **Minimal artifact addition:**
/// - `Operation::AddCountersToTargets` with optional `up_to` target cardinality
///   (and source-exclusion support).
pub(crate) fn lower_support(
    _ctx: &LoweringContext<'_>,
    _map: &Map<String, Value>,
    _targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    Err(err(
        "support is unrepresented (corpus emits `place_counters_on_targets` with \
         `support_source_context` and `up_to: N`); minimal artifact addition: \
         optional/multi-target `Operation::AddCountersToTargets`",
    ))
}

// ============================================================================
// Local strict helpers
// ============================================================================

pub(crate) fn require_ability<'a>(ctx: &'a LoweringContext<'_>) -> LoweringResult<&'a AbilityIR> {
    ctx.current_ability
        .ok_or_else(|| err("instruction lowering requires an active ability context"))
}

pub(crate) fn require_exact_keys(map: &Map<String, Value>, expected: &[&str]) -> LoweringResult<()> {
    for key in map.keys() {
        if !expected.contains(&key.as_str()) {
            return Err(err(format!("unexpected instruction field `{key}`")));
        }
    }
    for key in expected {
        if !map.contains_key(*key) {
            return Err(err(format!("missing required instruction field `{key}`")));
        }
    }
    Ok(())
}

pub(crate) fn req_field<'a>(map: &'a Map<String, Value>, key: &str) -> LoweringResult<&'a Value> {
    map.get(key)
        .ok_or_else(|| err(format!("missing required instruction field `{key}`")))
}

pub(crate) fn req_str<'a>(map: &'a Map<String, Value>, key: &str) -> LoweringResult<&'a str> {
    str_field(map, key).ok_or_else(|| err(format!("field `{key}` must be a string")))
}

pub(crate) fn as_positive_u32(value: &Value) -> Option<u32> {
    let raw = value.as_u64()?;
    let n = u32::try_from(raw).ok()?;
    (n > 0).then_some(n)
}

#[cfg(test)]
pub(crate) fn make_ctx_data(
    event: &str,
    zone: &str,
    target_schema: Option<Value>,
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
        capability_dependencies: vec![],
        coverage: vec!["generated_oracle_ir".to_string()],
        effects,
        target_schema,
        provenance: json!({ "face_id": "front" }),
        ..Default::default()
    };
    let record = CardRecord {
        oracle_id: "card-1".to_string(),
        name: "Test Counter Card".to_string(),
        layout: "normal".to_string(),
        type_line: if event == "resolve" {
            "Instant"
        } else {
            "Creature"
        }
        .to_string(),
        mana_cost: Some("{1}{G}".to_string()),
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

#[cfg(test)]
pub(crate) fn as_map(val: &Value) -> &Map<String, Value> {
    val.as_object().expect("test payload must be a JSON object")
}

#[cfg(test)]
pub(crate) fn creature_query() -> Value {
    json!({
        "colors_all": [],
        "colors_any": [],
        "controller": null,
        "exclude_ref": null,
        "excluded_types": [],
        "include_phased_out": false,
        "keywords_all": [],
        "known_to_actor": null,
        "owner": null,
        "subtypes_all": [],
        "supertypes_all": [],
        "tapped": null,
        "token": null,
        "types_all": ["creature"],
        "types_any": [],
        "zones": ["battlefield"]
    })
}

// ============================================================================
// Unit tests
// ============================================================================

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn fail_closed_handlers_report_exact_artifact_additions() {
        let (rec, prog) = make_ctx_data("resolve", "stack", None, vec![]);
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        let mut derivs = Vec::new();

        let sup = json!({ "op": "support", "amount": 2 });
        assert!(
            lower_support(&ctx, as_map(&sup), &[], &mut derivs)
                .unwrap_err()
                .message
                .contains("AddCountersToTargets")
        );
    }
}
