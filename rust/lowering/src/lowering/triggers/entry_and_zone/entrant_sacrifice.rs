//! Keep per-creature entry and the resulting sacrifice on the same occurrence.

use crate::lowering::context::LoweringResult;
use crate::lowering::input::AbilityIR;
use _np_rules_native::game::artifacts::{AbilityKind, CardType, ObjectPredicate};
use _np_rules_native::game::events::{SourceRoster, SubjectRelation, Timing, ZoneTiming};
use _np_rules_native::game::state::Zone;
use serde_json::{Map, Value, json};

fn expected() -> Value {
    json!({
        "actor":"$controller","count":1,"op":"choose_cards_apnap","players":["$context.controller"],
        "predicate":{"colors_all":[],"colors_any":[],"controller":null,"exclude_ref":null,"excluded_types":[],
        "include_phased_out":false,"keywords_all":[],"known_to_actor":null,"owner":null,"subtypes_all":[],
        "supertypes_all":[],"tapped":null,"token":null,"types_all":[],"types_any":["creature","land"],"zones":["battlefield"]},
        "prompt":"Choose the required permanent(s) to sacrifice.","then":"sacrifice","zone":"battlefield"
    })
}

pub(crate) fn matches(version: u16, ability: &AbilityIR, map: &Map<String, Value>) -> bool {
    version >= 6
        && ability.event == "creature.enter"
        && ability.active_zone == "battlefield"
        && ability.target_schema.is_none()
        && ability.cost_schema.is_none()
        && ability.trigger_limit.is_none()
        && !ability.has_coverage(super::super::COVERAGE_BATCH)
        && !ability.has_coverage(super::super::COVERAGE_INTERVENING)
        && ability.has_coverage("fixed-event-player-sacrifice")
        && [
            "choice.affected_player.fixed_sacrifice",
            "trigger.effect.fixed_event",
            "trigger.event.normalized_zone_change",
        ]
        .iter()
        .all(|cap| ability.has_capability(cap))
        && ability.event_condition.as_ref()
            == Some(&json!({"field":"token","op":"in","value":[false,true]}))
        && expected().as_object() == Some(map)
        && matches!(ability.effects.as_slice(), [effect] if effect.as_object() == Some(map))
}

pub(super) fn lower(version: u16, ability: &AbilityIR) -> LoweringResult<Option<AbilityKind>> {
    if !matches(version, ability, expected().as_object().unwrap()) {
        return Ok(None);
    }
    super::super::common::build_subscription(
        SourceRoster::Battlefield,
        Timing::Zone {
            transition: ZoneTiming::Enter,
            subject: SubjectRelation::Any,
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                types_all: vec![CardType::Creature],
                ..Default::default()
            },
            token: None,
            mana_value_at_most: None,
            equipped: None,
        },
        false,
        None,
        None,
    )
    .map(Some)
}
