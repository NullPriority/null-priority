//! Lowering handler for `grant_next_spell_cost_reduction` (schemas 1..=5).

use serde_json::{Map, Value};

use _np_rules_native::game::artifacts::action_targets::TargetRequirement;
use _np_rules_native::game::artifacts::instruction::{
    NextSpellCostAmount, NextSpellCostDuration, NextSpellCostGrant, Operation,
    SourceCostCharacteristic,
};
use _np_rules_native::game::artifacts::{
    CardType, ControllerRelation, ManaColor, ObjectPredicate, TokenDefinition,
};
use _np_rules_native::game::state::Zone;

use crate::lowering::context::{LoweringContext, LoweringResult, as_u16, err, str_field};
use crate::lowering::predicates::lower_object_predicate;

fn require_exact_keys(map: &Map<String, Value>, required: &[&str]) -> LoweringResult<()> {
    for key in map.keys() {
        if !required.contains(&key.as_str()) {
            return Err(err(format!("unexpected field `{key}`")));
        }
    }
    for key in required {
        if !map.contains_key(*key) {
            return Err(err(format!("missing required field `{key}`")));
        }
    }
    Ok(())
}

fn lower_spell_query(value: &Value, schema_version: u16) -> LoweringResult<ObjectPredicate> {
    lower_object_predicate(
        value,
        &[],
        ControllerRelation::Any,
        false,
        schema_version,
        false,
        false,
    )
}

fn is_instant_or_sorcery_query(pred: &ObjectPredicate) -> bool {
    let mut types = pred.types_any.clone();
    types.sort_by_key(|t| format!("{t:?}"));
    let mut expected = vec![CardType::Instant, CardType::Sorcery];
    expected.sort_by_key(|t| format!("{t:?}"));
    *pred
        == ObjectPredicate {
            types_any: pred.types_any.clone(),
            ..ObjectPredicate::default()
        }
        && types == expected
}

fn is_red_or_green_creature_query(pred: &ObjectPredicate) -> bool {
    let mut colors = pred.colors_any.clone();
    colors.sort_by_key(|c| format!("{c:?}"));
    let mut expected = vec![ManaColor::Green, ManaColor::Red];
    expected.sort_by_key(|c| format!("{c:?}"));
    *pred
        == ObjectPredicate {
            types_any: vec![CardType::Creature],
            colors_any: pred.colors_any.clone(),
            ..ObjectPredicate::default()
        }
        && colors == expected
}

fn is_artifact_creature_query(pred: &ObjectPredicate) -> bool {
    let mut types = pred.types_all.clone();
    types.sort_by_key(|t| format!("{t:?}"));
    let mut expected = vec![CardType::Artifact, CardType::Creature];
    expected.sort_by_key(|t| format!("{t:?}"));
    *pred
        == ObjectPredicate {
            types_all: pred.types_all.clone(),
            ..ObjectPredicate::default()
        }
        && types == expected
}

fn is_spacecraft_query(pred: &ObjectPredicate) -> bool {
    *pred
        == ObjectPredicate {
            subtypes_all: vec!["spacecraft".to_string()],
            ..ObjectPredicate::default()
        }
}

fn lower_v1_amount(value: &Value, schema_version: u16) -> LoweringResult<NextSpellCostAmount> {
    if let Some(n) = as_u16(value) {
        return Ok(NextSpellCostAmount::Fixed { amount: n });
    }
    let Some(obj) = value.as_object() else {
        return Err(err(
            "grant_next_spell_cost_reduction `amount` must be a non-negative integer or typed producer",
        ));
    };
    match str_field(obj, "kind") {
        Some("public_query_effect_amount") => {
            require_exact_keys(obj, &["kind", "schema_version", "coefficient", "quantity"])?;
            if obj.get("schema_version").and_then(as_u16) != Some(1)
                || obj.get("coefficient").and_then(as_u16) != Some(1)
            {
                return Err(err(
                    "grant_next_spell_cost_reduction public_query_effect_amount requires schema_version=1 and coefficient=1",
                ));
            }
            let qty = obj
                .get("quantity")
                .and_then(Value::as_object)
                .ok_or_else(|| err("public_query_effect_amount requires object `quantity`"))?;
            require_exact_keys(
                qty,
                &[
                    "schema_version",
                    "scope",
                    "query",
                    "counter_name",
                    "exclude_source",
                    "exclude_attached_object",
                ],
            )?;
            if qty.get("schema_version").and_then(as_u16) != Some(1)
                || str_field(qty, "scope") != Some("controller_zone")
                || !qty.get("counter_name").is_some_and(Value::is_null)
                || qty.get("exclude_source").and_then(Value::as_bool) != Some(false)
                || qty.get("exclude_attached_object").and_then(Value::as_bool) != Some(false)
            {
                return Err(err(
                    "grant_next_spell_cost_reduction quantity must be a closed controller_zone public query",
                ));
            }
            let query_val = qty
                .get("query")
                .ok_or_else(|| err("quantity requires `query`"))?;
            let query = lower_object_predicate(
                query_val,
                &[],
                ControllerRelation::ContextController,
                false,
                schema_version,
                false,
                false,
            )?;
            if query.zones != [Zone::Battlefield] {
                return Err(err(
                    "grant_next_spell_cost_reduction public_query requires battlefield zone",
                ));
            }
            Ok(NextSpellCostAmount::PublicQuery { query })
        }
        Some("scalar_effect_amount") => {
            require_exact_keys(
                obj,
                &[
                    "kind",
                    "schema_version",
                    "origin",
                    "characteristic",
                    "coefficient",
                    "binding_id",
                    "history_fact",
                ],
            )?;
            if obj.get("schema_version").and_then(as_u16) != Some(1)
                || str_field(obj, "origin") != Some("source_characteristic")
                || obj.get("coefficient").and_then(as_u16) != Some(1)
                || !obj.get("binding_id").is_some_and(Value::is_null)
                || !obj.get("history_fact").is_some_and(Value::is_null)
            {
                return Err(err(
                    "grant_next_spell_cost_reduction scalar_effect_amount requires source_characteristic schema_version=1 coefficient=1",
                ));
            }
            let characteristic = match str_field(obj, "characteristic") {
                Some("power") => SourceCostCharacteristic::Power,
                Some("toughness") => SourceCostCharacteristic::Toughness,
                _ => {
                    return Err(err(
                        "grant_next_spell_cost_reduction scalar_effect_amount requires power or toughness",
                    ));
                }
            };
            Ok(NextSpellCostAmount::SourceCharacteristic { characteristic })
        }
        _ => Err(err(
            "grant_next_spell_cost_reduction has unsupported `amount` producer kind",
        )),
    }
}

/// Lower `grant_next_spell_cost_reduction` (schemas 1..=5) into `Operation::GrantNextSpellCostReduction`.
pub(crate) fn lower_grant_next_spell_cost_reduction(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    _targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 6 {
        return Err(err(
            "grant_next_spell_cost_reduction requires schema_version >= 6",
        ));
    }
    if str_field(map, "op") != Some("grant_next_spell_cost_reduction") {
        return Err(err("expected op `grant_next_spell_cost_reduction`"));
    }
    let sv = map
        .get("schema_version")
        .and_then(as_u16)
        .ok_or_else(|| err("grant_next_spell_cost_reduction requires integer `schema_version`"))?;

    let grants = match sv {
        1 => {
            require_exact_keys(map, &["op", "schema_version", "spell_query", "amount"])?;
            let predicate = lower_spell_query(
                map.get("spell_query")
                    .ok_or_else(|| err("missing `spell_query`"))?,
                ctx.schema_version,
            )?;
            let amount = lower_v1_amount(
                map.get("amount").ok_or_else(|| err("missing `amount`"))?,
                ctx.schema_version,
            )?;
            vec![NextSpellCostGrant {
                predicate,
                amount,
                face_down_only: false,
                recurring: false,
                duration: NextSpellCostDuration::UntilEndOfTurn,
            }]
        }
        2 => {
            require_exact_keys(
                map,
                &[
                    "op",
                    "schema_version",
                    "spell_query",
                    "amount",
                    "face_down_only",
                ],
            )?;
            if map.get("amount").and_then(as_u16) != Some(1) {
                return Err(err(
                    "grant_next_spell_cost_reduction schema 2 requires amount=1",
                ));
            }
            let face_down_only = map
                .get("face_down_only")
                .and_then(Value::as_bool)
                .ok_or_else(|| err("schema 2 requires boolean `face_down_only`"))?;
            let predicate = lower_spell_query(
                map.get("spell_query")
                    .ok_or_else(|| err("missing `spell_query`"))?,
                ctx.schema_version,
            )?;
            let canonical_ok = if face_down_only {
                predicate == ObjectPredicate::default()
            } else {
                is_instant_or_sorcery_query(&predicate)
            };
            if !canonical_ok {
                return Err(err(
                    "grant_next_spell_cost_reduction schema 2 requires canonical spell_query",
                ));
            }
            vec![NextSpellCostGrant {
                predicate,
                amount: NextSpellCostAmount::Fixed { amount: 1 },
                face_down_only,
                recurring: true,
                duration: NextSpellCostDuration::UntilEndOfTurn,
            }]
        }
        3 => {
            require_exact_keys(map, &["op", "schema_version", "spell_query", "amount"])?;
            if map.get("amount").and_then(as_u16) != Some(1) {
                return Err(err(
                    "grant_next_spell_cost_reduction schema 3 requires amount=1",
                ));
            }
            let predicate = lower_spell_query(
                map.get("spell_query")
                    .ok_or_else(|| err("missing `spell_query`"))?,
                ctx.schema_version,
            )?;
            if !is_instant_or_sorcery_query(&predicate) {
                return Err(err(
                    "grant_next_spell_cost_reduction schema 3 requires instant or sorcery spell_query",
                ));
            }
            vec![NextSpellCostGrant {
                predicate,
                amount: NextSpellCostAmount::Fixed { amount: 1 },
                face_down_only: false,
                recurring: true,
                duration: NextSpellCostDuration::UntilNextTurn,
            }]
        }
        4 => {
            require_exact_keys(map, &["op", "schema_version", "spell_query", "amount"])?;
            if map.get("amount").and_then(as_u16) != Some(0) {
                return Err(err(
                    "grant_next_spell_cost_reduction schema 4 requires amount=0",
                ));
            }
            let predicate = lower_spell_query(
                map.get("spell_query")
                    .ok_or_else(|| err("missing `spell_query`"))?,
                ctx.schema_version,
            )?;
            if !is_red_or_green_creature_query(&predicate) {
                return Err(err(
                    "grant_next_spell_cost_reduction schema 4 requires red or green creature spell_query",
                ));
            }
            vec![NextSpellCostGrant {
                predicate,
                amount: NextSpellCostAmount::WithoutManaCost,
                face_down_only: false,
                recurring: false,
                duration: NextSpellCostDuration::UntilEndOfTurn,
            }]
        }
        5 => {
            require_exact_keys(
                map,
                &[
                    "op",
                    "schema_version",
                    "spell_queries",
                    "keyword",
                    "duration",
                ],
            )?;
            if str_field(map, "keyword") != Some("Undaunted")
                || str_field(map, "duration") != Some("until_end_of_turn")
            {
                return Err(err(
                    "grant_next_spell_cost_reduction schema 5 requires keyword=Undaunted and duration=until_end_of_turn",
                ));
            }
            let queries = map
                .get("spell_queries")
                .and_then(Value::as_array)
                .ok_or_else(|| err("schema 5 requires array `spell_queries`"))?;
            if queries.len() != 2 {
                return Err(err(
                    "grant_next_spell_cost_reduction schema 5 requires exactly two spell_queries",
                ));
            }
            let q0 = lower_spell_query(&queries[0], ctx.schema_version)?;
            let q1 = lower_spell_query(&queries[1], ctx.schema_version)?;
            if !is_artifact_creature_query(&q0) || !is_spacecraft_query(&q1) {
                return Err(err(
                    "grant_next_spell_cost_reduction schema 5 requires artifact creature and Spacecraft spell_queries",
                ));
            }
            vec![
                NextSpellCostGrant {
                    predicate: q0,
                    amount: NextSpellCostAmount::OpponentCount,
                    face_down_only: false,
                    recurring: false,
                    duration: NextSpellCostDuration::UntilEndOfTurn,
                },
                NextSpellCostGrant {
                    predicate: q1,
                    amount: NextSpellCostAmount::OpponentCount,
                    face_down_only: false,
                    recurring: false,
                    duration: NextSpellCostDuration::UntilEndOfTurn,
                },
            ]
        }
        _ => {
            return Err(err(format!(
                "unsupported grant_next_spell_cost_reduction schema_version `{sv}`"
            )));
        }
    };

    Ok(Operation::GrantNextSpellCostReduction { grants })
}
