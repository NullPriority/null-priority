//! Existential public thresholds bind one opponent at a time.
use super::METRIC_KEYS_V1;
use crate::lowering::context::{
    LoweringContext, LoweringError, LoweringResult, exact_keys, exact_u16,
};
use crate::lowering::predicates::lower_object_predicate;
use _np_rules_native::game::artifacts::action_targets::CastPriceRule;
use _np_rules_native::game::artifacts::{CardType, ControllerRelation, ObjectPredicate};
use _np_rules_native::game::state::Zone;
use serde_json::{Value, json};

pub(super) fn lower(
    ctx: &LoweringContext<'_>,
    raw: &Value,
) -> LoweringResult<Option<CastPriceRule>> {
    if raw["kind"] != "fixed_public_threshold" {
        return Ok(None);
    }
    let Some([entry]) = raw["queries"].as_array().map(Vec::as_slice) else {
        return Ok(None);
    };
    if entry["scope"] != "any_opponent" {
        return Ok(None);
    }
    let Some(fields) = raw.as_object() else {
        return Ok(None);
    };
    if !exact_keys(fields, &METRIC_KEYS_V1)
        || raw["schema_version"] != 1
        || raw["require_all"] != false
        || !raw["color"].is_null()
        || !raw["turn_fact"].is_null()
        || entry
            .as_object()
            .is_none_or(|map| !exact_keys(map, &["schema_version", "scope", "query"]))
        || entry["schema_version"] != 1
    {
        return Err(LoweringError::native(
            "opponent threshold requires an exact public query",
        ));
    }
    let query = &entry["query"];
    let minimum = if raw["minimum"].is_null() {
        None
    } else {
        Some(exact_u16(&raw["minimum"], "opponent threshold minimum")?)
    };
    let maximum = if raw["maximum"].is_null() {
        None
    } else {
        Some(exact_u16(&raw["maximum"], "opponent threshold maximum")?)
    };
    if query["zones"] == json!(["battlefield"]) {
        let predicate = lower_object_predicate(
            query,
            &[Zone::Battlefield],
            ControllerRelation::Any,
            false,
            ctx.schema_version,
            false,
            false,
        )?;
        let land = ObjectPredicate {
            zones: vec![Zone::Battlefield],
            types_all: vec![CardType::Land],
            ..Default::default()
        };
        if minimum.is_none()
            && maximum == Some(0)
            && predicate
                == (ObjectPredicate {
                    supertypes_all: vec!["basic".into()],
                    ..land.clone()
                })
        {
            return Ok(Some(CastPriceRule::OpponentWithoutBasicLand));
        }
        if let (Some(minimum @ 1..), None) = (minimum, maximum)
            && predicate == land
        {
            return Ok(Some(CastPriceRule::OpponentLandThreshold { minimum }));
        }
    }
    if query["zones"] == json!(["graveyard"]) {
        let predicate = lower_object_predicate(
            query,
            &[Zone::Graveyard],
            ControllerRelation::Any,
            false,
            ctx.schema_version,
            false,
            false,
        )?;
        if let (Some(minimum @ 1..), None) = (minimum, maximum)
            && predicate
                == (ObjectPredicate {
                    zones: vec![Zone::Graveyard],
                    token: Some(false),
                    ..Default::default()
                })
        {
            return Ok(Some(CastPriceRule::OpponentGraveyardThreshold { minimum }));
        }
    }
    Ok(None)
}
