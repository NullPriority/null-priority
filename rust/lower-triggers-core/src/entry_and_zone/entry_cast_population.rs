//! Closed population riders on the controller's source-entry cast.

use np_lowering_input::context::{LoweringResult, err, exact_keys, exact_u32};
use np_card_program::event_spec::{EntryCastPopulation, InterveningCondition};
use serde_json::{Map, Value};

pub(super) fn lower(map: &Map<String, Value>) -> LoweringResult<Option<InterveningCondition>> {
    if !map.contains_key("minimum_other_creatures")
        && !map.contains_key("graveyard_subtype_minimum")
    {
        return Ok(None);
    }
    if map.get("field").and_then(Value::as_str) != Some("source_entry_cast_by_controller")
        || map.get("op").and_then(Value::as_str) != Some("eq")
        || map.get("value").and_then(Value::as_bool) != Some(true)
    {
        return Err(err(
            "entry cast population requires the original controller's cast",
        ));
    }
    let population = if exact_keys(
        map,
        &["field", "op", "value", "origin", "minimum_other_creatures"],
    ) && map["origin"].as_str() == Some("hand")
    {
        let minimum = exact_u32(&map["minimum_other_creatures"], "other creatures threshold")?;
        if minimum == 0 {
            return Err(err("other creatures threshold must be positive"));
        }
        EntryCastPopulation::OtherBattlefieldCreatures { minimum }
    } else if exact_keys(map, &["field", "op", "value", "graveyard_subtype_minimum"]) {
        let requirement = map["graveyard_subtype_minimum"]
            .as_object()
            .filter(|requirement| exact_keys(requirement, &["minimum", "subtypes"]))
            .ok_or_else(|| {
                err("entry cast graveyard requirement must contain its exact count and subtype set")
            })?;
        let minimum = exact_u32(&requirement["minimum"], "graveyard subtype threshold")?;
        let mut subtypes = np_lowering_input::context::exact_str_list(
            &requirement["subtypes"],
            "graveyard subtype set",
        )?
        .into_iter()
        .map(str::to_owned)
        .collect::<Vec<_>>();
        subtypes.sort();
        if minimum == 0
            || !(1..=4).contains(&subtypes.len())
            || subtypes.windows(2).any(|pair| pair[0] == pair[1])
        {
            return Err(err(
                "entry cast graveyard count needs a positive bound and distinct subtypes",
            ));
        }
        EntryCastPopulation::ControllerGraveyardSubtypes { minimum, subtypes }
    } else {
        return Err(err("unsupported source entry cast population shape"));
    };
    Ok(Some(InterveningCondition::SourceEntryCastPopulation {
        population,
    }))
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    #[test]
    fn cast_population_lowering_keeps_exact_origin_and_distinct_qualifiers() {
        let mut hand = json!({"field":"source_entry_cast_by_controller", "op":"eq","value":true,
            "origin":"hand", "minimum_other_creatures":5 });
        assert_eq!(
            lower(hand.as_object().unwrap()).unwrap(),
            Some(InterveningCondition::SourceEntryCastPopulation {
                population: EntryCastPopulation::OtherBattlefieldCreatures { minimum: 5 }
            })
        );
        hand["origin"] = json!("graveyard");
        assert!(lower(hand.as_object().unwrap()).is_err());
        let mut graveyard = json!({"field":"source_entry_cast_by_controller", "op":"eq","value":true,
            "graveyard_subtype_minimum": {"minimum":3,"subtypes":["dragon","lesson"]} });
        assert_eq!(
            lower(graveyard.as_object().unwrap()).unwrap(),
            Some(InterveningCondition::SourceEntryCastPopulation {
                population: EntryCastPopulation::ControllerGraveyardSubtypes {
                    minimum: 3,
                    subtypes: vec!["dragon".into(), "lesson".into()]
                }
            })
        );
        graveyard["graveyard_subtype_minimum"]["subtypes"] = json!(["dragon", "dragon"]);
        assert!(lower(graveyard.as_object().unwrap()).is_err());
    }
}
