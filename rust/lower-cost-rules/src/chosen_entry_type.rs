//! The two source-spanned parts of a choice and a self-subtype addition.

use np_lowering_input::context::{LoweringContext, LoweringError, LoweringResult};
use np_lowering_input::input::AbilityIR;
use np_card_program::artifacts::{AbilityKind, EntryRule};
use serde_json::{Value, json};

const ENTRY: &str = "replacement.zone.entry-self-chosen-subtype.v5";
const STATIC: &str = "continuous.characteristics.self-chosen-subtype.v1";
const CAPABILITIES: [&str; 2] = [
    "continuous.characteristics.self_chosen_creature_type_addition",
    "zone.entry.public_designation",
];

fn invalid() -> LoweringError {
    LoweringError::native(
        "chosen self creature type requires its complete same-face choice and subtype effect",
    )
}

fn matches_fragment(ability: &AbilityIR, entry: bool) -> bool {
    let expected = if entry {
        json!({
            "designation": "creature_type",
            "event": "zone.change",
            "handler_id": ENTRY,
            "requires_complete_card_program": true,
            "schema_version": 5,
        })
    } else {
        json!({
            "event": "characteristics.evaluate",
            "handler_id": STATIC,
            "requires_complete_card_program": true,
            "schema_version": 1,
        })
    };
    ability.event
        == (if entry {
            "zone.change"
        } else {
            "characteristics.evaluate"
        })
        && ability.active_zone == (if entry { "all" } else { "battlefield" })
        && !ability.requires_arbiter
        && ability.trust_level == "trusted"
        && ability.handlers == [expected]
        && ability.capability_dependencies.len() == CAPABILITIES.len()
        && CAPABILITIES.iter().all(|cap| ability.has_capability(cap))
        && ability.effects.is_empty()
        && ability.modes.is_empty()
        && ability.target_schema.is_none()
        && ability.cost_schema.is_none()
        && ability.destination.is_none()
        && ability.event_condition.as_ref().is_none_or(Value::is_null)
        && ability.trigger_limit.is_none()
}

pub fn lower(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    entry: bool,
) -> LoweringResult<Option<AbilityKind>> {
    let own = if entry { ENTRY } else { STATIC };
    if !ability
        .handlers
        .iter()
        .any(|handler| handler["handler_id"] == own)
    {
        return Ok(None);
    }
    ctx.require_version(6, "chosen self creature type")?;
    let face = ctx.face.ok_or_else(invalid)?;
    let current = |sibling: &AbilityIR| {
        sibling.resolved_face_id() == Some(face.face_id.as_str())
            && sibling.key == format!("{}:{}", ctx.record.oracle_id, sibling.ability_id)
    };
    let mut counterpart = ctx
        .program
        .abilities
        .iter()
        .filter(|sibling| current(sibling) && matches_fragment(sibling, !entry));
    let other = counterpart.next().ok_or_else(invalid)?;
    if !current(ability)
        || !matches_fragment(ability, entry)
        || counterpart.next().is_some()
        || other.key == ability.key
    {
        return Err(invalid());
    }
    let (choose, apply) = if entry {
        (ability, other)
    } else {
        (other, ability)
    };
    if !matches!((choose.source_line(), apply.source_line()),
        (Some(line), Some(next)) if line > 0 && line.checked_add(1) == Some(next))
    {
        return Err(invalid());
    }
    Ok(Some(if entry {
        AbilityKind::Entry {
            rule: EntryRule::ChooseCreatureType {
                options: Vec::new(),
                counter_per_controlled: None,
            },
        }
    } else {
        AbilityKind::AddChosenCreatureTypeToSource
    }))
}
