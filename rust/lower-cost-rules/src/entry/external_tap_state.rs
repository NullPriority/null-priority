//! Tap-dependent external entry replacements over all other permanents.

use super::{AbilityIR, EntryRule, LoweringError, LoweringResult, Map, Value};
use serde_json::json;

pub(super) fn lower(
    ability: &AbilityIR,
    map: &Map<String, Value>,
) -> LoweringResult<Option<EntryRule>> {
    let Some(tapped) = map.get("source_tapped").and_then(Value::as_bool) else {
        return Ok(None);
    };
    let exact = json!({
        "event":"zone.change", "handler_id":"replacement.zone.external-entry-state.v2",
        "schema_version":2, "source_relation":"all", "source_tapped":tapped,
        "exclude_source":true, "tapped":tapped,
        "subject_queries":[{
            "colors_all":[],"colors_any":[],"controller":null,"exclude_ref":null,"excluded_types":[],
            "include_phased_out":false,"keywords_all":[],"known_to_actor":null,"owner":null,
            "subtypes_all":[],"supertypes_all":[],"tapped":null,"token":null,"types_all":[],
            "types_any":[],"zones":["battlefield"],
        }],
    });
    if ability.active_zone != "battlefield"
        || ability.event != "zone.change"
        || ability
            .event_condition
            .as_ref()
            .is_some_and(|condition| !condition.is_null())
        || !ability.effects.is_empty()
        || !ability.modes.is_empty()
        || exact.as_object() != Some(map)
    {
        return Err(LoweringError::native(
            "tap-dependent entry must cover exactly all other permanents",
        ));
    }
    Ok(Some(EntryRule::OtherPermanentsEnterWithSourceTapState {
        source_tapped: tapped,
    }))
}
