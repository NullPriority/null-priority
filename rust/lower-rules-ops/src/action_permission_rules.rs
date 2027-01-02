//! Closed lowering for Wave 6C static `action.permission` rules.
//!
//! Handles the 5 closed battlefield handler families whose runtime semantics
//! are wired completely end-to-end:
//! - `permission.action.forest-play-from-own-graveyard.v1`
//! - `permission.action.activate-controlled-creature-as-haste.v1`
//! - `permission.action.controlled-planeswalker-loyalty-twice.v1`
//! - `permission.action.self-loyalty-instant.v1`
//! - `permission.action.library-top-action.v2` (`qualifier: "opponent_more_lands"`,
//!   land-only unqualified query)

#[allow(unused_imports)]
use np_card_program::OperationValidateExt;
use np_card_program::artifacts::AbilityKind;
use np_card_program::permission_spec::action_permission_rules::{
    ActionPermissionRule, HANDLER_ACTIVATE_CONTROLLED_CREATURE_AS_HASTE,
    HANDLER_CONTROLLED_PLANESWALKER_LOYALTY_TWICE, HANDLER_ENTERED_SELF_LOYALTY_INSTANT,
    HANDLER_FOREST_PLAY_OWN_GRAVEYARD, HANDLER_LIBRARY_TOP_ACTION_V2, HANDLER_SELF_LOYALTY_INSTANT,
};
use serde_json::Value;

use np_lowering_input::context::{LoweringContext, LoweringError, LoweringResult};
use np_lowering_input::input::AbilityIR;

const EVENT_ACTION_PERMISSION: &str = "action.permission";
const CAP_FOREST_PLAY_OWN_GRAVEYARD: &str = "land.play.from_own_graveyard";
const CAP_ACTIVATE_CREATURE_AS_HASTE: &str = "activation.permission.controlled_creature_as_haste";
const CAP_CONTROLLED_LOYALTY_TWICE: &str =
    "activation.permission.controlled_planeswalker_loyalty_twice";
const CAP_SELF_LOYALTY_INSTANT: &str = "activation.permission.self_loyalty_instant";
const CAP_LIBRARY_TOP_QUALIFIED: &str = "library.action.top.qualified";
const CAP_LIBRARY_TOP_STATIC: &str = "library.action.top.static";
const CAP_LIBRARY_TOP_MANA_VALUE: &str = "library.action.top.mana_value";
const CAP_LIBRARY_TOP_TURN_HISTORY: &str = "library.action.top.turn_history";
const CAP_DISTINCT_PUBLIC_CHAR_COUNT: &str =
    "quantity_expression.distinct_public_characteristic_count";
const CAP_PUBLIC_CHAR_AGGREGATE: &str = "quantity_expression.public_characteristic_aggregate";
const CAP_HISTORY_FIXED_PUBLIC_QUERY: &str = "condition.history.fixed_public_query";
const CAP_PERMANENT_CLASS_FIXED_LIFECYCLE: &str = "permanent.class.fixed_lifecycle";

const PERMISSION_KEYS: &[&str] = &["event", "handler_id", "permission", "schema_version"];
const LIBRARY_TOP_V2_KEYS: &[&str] = &[
    "event",
    "handler_id",
    "land_queries",
    "qualifier",
    "schema_version",
    "spell_queries",
];
const LIBRARY_TOP_V2_MIN_MV_KEYS: &[&str] = &[
    "event",
    "handler_id",
    "land_queries",
    "minimum_spell_mana_value",
    "qualifier",
    "schema_version",
    "spell_queries",
];
const COLORLESS_SPELL_QUERY_KEYS: &[&str] = &[
    "colorless",
    "colors_all",
    "colors_any",
    "controller",
    "exclude_ref",
    "excluded_subtypes",
    "excluded_types",
    "include_phased_out",
    "keywords_all",
    "known_to_actor",
    "owner",
    "state_predicate",
    "subtypes_all",
    "subtypes_any",
    "supertypes_all",
    "tapped",
    "token",
    "types_all",
    "types_any",
    "zones",
];
const LAND_QUERY_KEYS: &[&str] = &[
    "colors_all",
    "colors_any",
    "controller",
    "exclude_ref",
    "excluded_types",
    "include_phased_out",
    "keywords_all",
    "known_to_actor",
    "owner",
    "subtypes_all",
    "supertypes_all",
    "tapped",
    "token",
    "types_all",
    "types_any",
    "zones",
];

fn has_exact_keys(value: &Value, expected: &[&str]) -> bool {
    let Some(map) = value.as_object() else {
        return false;
    };
    map.len() == expected.len() && expected.iter().all(|key| map.contains_key(*key))
}

fn require_battlefield_static_shell(ability: &AbilityIR, label: &str) -> LoweringResult<()> {
    if ability.event != EVENT_ACTION_PERMISSION
        || ability.active_zone != "battlefield"
        || ability.event_condition.is_some()
        || ability.cost_schema.is_some()
        || ability.target_schema.is_some()
        || ability.trigger_limit.is_some()
        || ability.destination.is_some()
        || !ability.effects.is_empty()
        || !ability.modes.is_empty()
    {
        return Err(LoweringError::native(format!(
            "{label} requires a static battlefield action.permission shell with no extra operands"
        )));
    }
    Ok(())
}

fn require_exact_capabilities(
    ability: &AbilityIR,
    required: &[&str],
    label: &str,
) -> LoweringResult<()> {
    if ability.capability_dependencies.len() == required.len()
        && required.iter().all(|cap| ability.has_capability(cap))
    {
        Ok(())
    } else {
        Err(LoweringError::native(format!(
            "{label} capability_dependencies do not match closed contract"
        )))
    }
}

fn is_empty_array(value: &Value) -> bool {
    value.as_array().is_some_and(Vec::is_empty)
}

fn is_unqualified_land_query(value: &Value) -> bool {
    if !has_exact_keys(value, LAND_QUERY_KEYS) {
        return false;
    }
    let Some(map) = value.as_object() else {
        return false;
    };
    let types_ok = map["types_all"]
        .as_array()
        .is_some_and(|arr| arr.len() == 1 && arr[0].as_str() == Some("land"));
    types_ok
        && is_empty_array(&map["colors_all"])
        && is_empty_array(&map["colors_any"])
        && map["controller"].is_null()
        && map["exclude_ref"].is_null()
        && is_empty_array(&map["excluded_types"])
        && map["include_phased_out"].as_bool() == Some(false)
        && is_empty_array(&map["keywords_all"])
        && map["known_to_actor"].is_null()
        && map["owner"].is_null()
        && is_empty_array(&map["subtypes_all"])
        && is_empty_array(&map["supertypes_all"])
        && map["tapped"].is_null()
        && map["token"].is_null()
        && is_empty_array(&map["types_any"])
        && is_empty_array(&map["zones"])
}

fn is_unqualified_nonland_spell_query(value: &Value, required_type: Option<&str>) -> bool {
    if !has_exact_keys(value, LAND_QUERY_KEYS) {
        return false;
    }
    let Some(map) = value.as_object() else {
        return false;
    };
    let types_ok = match required_type {
        Some(ty) => map["types_all"]
            .as_array()
            .is_some_and(|arr| arr.len() == 1 && arr[0].as_str() == Some(ty)),
        None => is_empty_array(&map["types_all"]),
    };
    let excluded_ok = map["excluded_types"]
        .as_array()
        .is_some_and(|arr| arr.len() == 1 && arr[0].as_str() == Some("land"));
    types_ok
        && excluded_ok
        && is_empty_array(&map["colors_all"])
        && is_empty_array(&map["colors_any"])
        && map["controller"].is_null()
        && map["exclude_ref"].is_null()
        && map["include_phased_out"].as_bool() == Some(false)
        && is_empty_array(&map["keywords_all"])
        && map["known_to_actor"].is_null()
        && map["owner"].is_null()
        && is_empty_array(&map["subtypes_all"])
        && is_empty_array(&map["supertypes_all"])
        && map["tapped"].is_null()
        && map["token"].is_null()
        && is_empty_array(&map["types_any"])
        && is_empty_array(&map["zones"])
}

fn is_colorless_nonland_spell_query(value: &Value) -> bool {
    if !has_exact_keys(value, COLORLESS_SPELL_QUERY_KEYS) {
        return false;
    }
    let Some(map) = value.as_object() else {
        return false;
    };
    let excluded_ok = map["excluded_types"]
        .as_array()
        .is_some_and(|arr| arr.len() == 1 && arr[0].as_str() == Some("land"));
    map["colorless"].as_bool() == Some(true)
        && excluded_ok
        && is_empty_array(&map["colors_all"])
        && is_empty_array(&map["colors_any"])
        && map["controller"].is_null()
        && map["exclude_ref"].is_null()
        && is_empty_array(&map["excluded_subtypes"])
        && map["include_phased_out"].as_bool() == Some(false)
        && is_empty_array(&map["keywords_all"])
        && map["known_to_actor"].is_null()
        && map["owner"].is_null()
        && map["state_predicate"].is_null()
        && is_empty_array(&map["subtypes_all"])
        && is_empty_array(&map["subtypes_any"])
        && is_empty_array(&map["supertypes_all"])
        && map["tapped"].is_null()
        && map["token"].is_null()
        && is_empty_array(&map["types_all"])
        && is_empty_array(&map["types_any"])
        && is_empty_array(&map["zones"])
}

/// Lower one of the 5 closed Wave 6C static `action.permission` handlers into
/// `AbilityKind::ActionPermissionRule`, or return `Ok(None)` when the ability
/// is unrelated (including non-admitted `library-top-action.v2` qualifiers).
pub fn lower_action_permission_rule(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
) -> LoweringResult<Option<AbilityKind>> {
    if ctx.schema_version < 6
        || ability.event != EVENT_ACTION_PERMISSION
        || ability.handlers.len() != 1
    {
        return Ok(None);
    }
    let handler = &ability.handlers[0];
    let Some(handler_id) = handler.get("handler_id").and_then(Value::as_str) else {
        return Ok(None);
    };
    let rule = match handler_id {
        "permission.action.library-top-mana-value-life.v1" => {
            require_battlefield_static_shell(ability, "library-top life price")?;
            require_exact_capabilities(ability, &["library.action.top.mana_value_life", "library.action.top.static"], "library-top life price")?;
            if !has_exact_keys(handler, &["event", "handler_id", "land_queries", "spell_queries", "schema_version"])
                || handler["schema_version"].as_u64() != Some(1)
                || handler["event"].as_str() != Some("action.permission")
                || !handler["land_queries"].as_array().is_some_and(|rows|
                    matches!(rows.as_slice(), [row] if is_unqualified_land_query(row)))
                || !handler["spell_queries"].as_array().is_some_and(|rows|
                    matches!(rows.as_slice(), [row] if is_unqualified_nonland_spell_query(row, None)))
            {
                return Err(LoweringError::native("library-top life price requires its exact unqualified land and nonland spell queries"));
            }
            let line = ability.source_line().ok_or_else(|| LoweringError::native("library-top life price lacks source line"))?;
            np_lower_cast_perms::cast_permissions::verify_front_source_line(ctx, ability, u64::from(line),
                "You may play lands and cast spells from the top of your library. If you cast a spell this way, pay life equal to its mana value rather than pay its mana cost.",
                "library-top life price")?;
            ActionPermissionRule::LibraryTopLife
        }
        "permission.action.mulligan-redraw.v1" => {
            require_exact_capabilities(ability, &["game.opening_hand.exile_and_redraw"], "mulligan redraw")?;
            if ability.active_zone != "hand" || ability.event_condition.is_some()
                || ability.cost_schema.is_some() || ability.target_schema.is_some()
                || ability.trigger_limit.is_some() || ability.destination.is_some()
                || !ability.effects.is_empty() || !ability.modes.is_empty()
                || !has_exact_keys(handler, &["event", "handler_id", "permission",
                    "requires_complete_card_program", "schema_version"])
                || handler["schema_version"].as_u64() != Some(1)
                || handler["event"].as_str() != Some("action.permission")
                || handler["permission"].as_str() != Some("mulligan_redraw")
                || handler["requires_complete_card_program"].as_bool() != Some(true)
            {
                return Err(LoweringError::native("mulligan redraw requires its exact hand source contract"));
            }
            let line = ability.source_line().ok_or_else(|| LoweringError::native("mulligan redraw lacks source line"))?;
            np_lower_cast_perms::cast_permissions::verify_front_source_line(ctx, ability, u64::from(line),
                "Any time you could mulligan and this card is in your hand, you may exile all the cards from your hand, then draw that many cards. (You can do this in addition to taking mulligans.)",
                "mulligan redraw")?;
            ActionPermissionRule::OpeningHandExileRedraw
        }
        HANDLER_FOREST_PLAY_OWN_GRAVEYARD => lower_simple_permission(
            ability,
            handler,
            HANDLER_FOREST_PLAY_OWN_GRAVEYARD,
            CAP_FOREST_PLAY_OWN_GRAVEYARD,
            "forest_play_from_own_graveyard",
            ActionPermissionRule::ForestPlayOwnGraveyard,
        )?,
        HANDLER_ACTIVATE_CONTROLLED_CREATURE_AS_HASTE => lower_simple_permission(
            ability,
            handler,
            HANDLER_ACTIVATE_CONTROLLED_CREATURE_AS_HASTE,
            CAP_ACTIVATE_CREATURE_AS_HASTE,
            "activate_controlled_creature_as_haste",
            ActionPermissionRule::ActivateControlledCreatureAsHaste,
        )?,
        HANDLER_CONTROLLED_PLANESWALKER_LOYALTY_TWICE => lower_simple_permission(
            ability,
            handler,
            HANDLER_CONTROLLED_PLANESWALKER_LOYALTY_TWICE,
            CAP_CONTROLLED_LOYALTY_TWICE,
            "activate_controlled_loyalty_twice",
            ActionPermissionRule::ActivateControlledLoyaltyTwice,
        )?,
        HANDLER_SELF_LOYALTY_INSTANT => lower_simple_permission(
            ability,
            handler,
            HANDLER_SELF_LOYALTY_INSTANT,
            CAP_SELF_LOYALTY_INSTANT,
            "activate_source_loyalty_at_instant",
            ActionPermissionRule::ActivateSourceLoyaltyAtInstant,
        )?,
        HANDLER_ENTERED_SELF_LOYALTY_INSTANT => lower_simple_permission(
            ability,
            handler,
            HANDLER_ENTERED_SELF_LOYALTY_INSTANT,
            CAP_SELF_LOYALTY_INSTANT,
            "activate_entered_source_loyalty_at_instant",
            ActionPermissionRule::ActivateEnteredSourceLoyaltyAtInstant,
        )?,
        HANDLER_LIBRARY_TOP_ACTION_V2 => {
            let Some(matched) = lower_opponent_more_lands_library_top(ability, handler)? else {
                return Ok(None);
            };
            matched
        }
        _ => return Ok(None),
    };
    rule.validate()
        .map_err(|error| LoweringError::native(error.to_string()))?;
    Ok(Some(AbilityKind::ActionPermissionRule { rule }))
}

fn lower_simple_permission(
    ability: &AbilityIR,
    handler: &Value,
    expected_handler_id: &str,
    expected_capability: &str,
    expected_permission: &str,
    rule: ActionPermissionRule,
) -> LoweringResult<ActionPermissionRule> {
    require_battlefield_static_shell(ability, expected_handler_id)?;
    require_exact_capabilities(ability, &[expected_capability], expected_handler_id)?;
    if !has_exact_keys(handler, PERMISSION_KEYS)
        || handler["schema_version"].as_u64() != Some(1)
        || handler["event"].as_str() != Some(EVENT_ACTION_PERMISSION)
        || handler["handler_id"].as_str() != Some(expected_handler_id)
        || handler["permission"].as_str() != Some(expected_permission)
    {
        return Err(LoweringError::native(format!(
            "{expected_handler_id} requires a closed v1 action.permission carrier"
        )));
    }
    Ok(rule)
}

fn lower_opponent_more_lands_library_top(
    ability: &AbilityIR,
    handler: &Value,
) -> LoweringResult<Option<ActionPermissionRule>> {
    let Some(qualifier) = handler.get("qualifier").and_then(Value::as_str) else {
        return Ok(None);
    };
    let (expected_keys, required_caps): (&[&str], &[&str]) = match qualifier {
        "opponent_more_lands"
        | "artifact_or_colorless_spell"
        | "chosen_creature_type"
        | "attached_to_creature" => (
            LIBRARY_TOP_V2_KEYS,
            &[CAP_LIBRARY_TOP_QUALIFIED, CAP_LIBRARY_TOP_STATIC],
        ),
        "distinct_creature_powers" => (
            LIBRARY_TOP_V2_KEYS,
            &[
                CAP_LIBRARY_TOP_QUALIFIED,
                CAP_LIBRARY_TOP_STATIC,
                CAP_DISTINCT_PUBLIC_CHAR_COUNT,
                CAP_PUBLIC_CHAR_AGGREGATE,
            ],
        ),
        "minimum_spell_mana_value" => (
            LIBRARY_TOP_V2_MIN_MV_KEYS,
            &[
                CAP_LIBRARY_TOP_MANA_VALUE,
                CAP_LIBRARY_TOP_QUALIFIED,
                CAP_LIBRARY_TOP_STATIC,
            ],
        ),
        "source_attacked_this_turn" => (
            LIBRARY_TOP_V2_KEYS,
            &[
                CAP_LIBRARY_TOP_QUALIFIED,
                CAP_LIBRARY_TOP_STATIC,
                CAP_LIBRARY_TOP_TURN_HISTORY,
            ],
        ),
        "controller_cast_this_turn" => (
            LIBRARY_TOP_V2_KEYS,
            &[
                CAP_HISTORY_FIXED_PUBLIC_QUERY,
                CAP_LIBRARY_TOP_QUALIFIED,
                CAP_LIBRARY_TOP_STATIC,
                CAP_LIBRARY_TOP_TURN_HISTORY,
                CAP_PERMANENT_CLASS_FIXED_LIFECYCLE,
            ],
        ),
        // Leave other qualifiers (e.g. `power_four_haste`, which requires granting
        // haste EOT to spells cast from the top of the library) unlowered so they
        // fail closed honestly.
        _ => return Ok(None),
    };
    require_battlefield_static_shell(ability, HANDLER_LIBRARY_TOP_ACTION_V2)?;
    require_exact_capabilities(ability, required_caps, HANDLER_LIBRARY_TOP_ACTION_V2)?;
    if !has_exact_keys(handler, expected_keys)
        || handler["schema_version"].as_u64() != Some(2)
        || handler["event"].as_str() != Some(EVENT_ACTION_PERMISSION)
        || handler["handler_id"].as_str() != Some(HANDLER_LIBRARY_TOP_ACTION_V2)
        || handler["qualifier"].as_str() != Some(qualifier)
    {
        return Err(LoweringError::native(format!(
            "library-top-action.v2 {qualifier} requires a closed v2 carrier"
        )));
    }
    let Some(spells) = handler["spell_queries"].as_array() else {
        return Err(LoweringError::native(
            "library-top-action.v2 spell_queries must be an array",
        ));
    };
    let Some(lands) = handler["land_queries"].as_array() else {
        return Err(LoweringError::native(
            "library-top-action.v2 land_queries must be an array",
        ));
    };
    let has_only_unqualified_land = lands.len() == 1 && is_unqualified_land_query(&lands[0]);
    let has_only_unqualified_nonland =
        spells.len() == 1 && is_unqualified_nonland_spell_query(&spells[0], None);
    let has_only_creature_spell =
        spells.len() == 1 && is_unqualified_nonland_spell_query(&spells[0], Some("creature"));
    let rule = match qualifier {
        "opponent_more_lands" => {
            if !spells.is_empty() || !has_only_unqualified_land {
                return Err(LoweringError::native(
                    "library-top-action.v2 opponent_more_lands supports only unqualified land queries",
                ));
            }
            ActionPermissionRule::LibraryTopLandPlayOpponentMoreLands
        }
        "distinct_creature_powers" => {
            if !lands.is_empty() || !has_only_creature_spell {
                return Err(LoweringError::native(
                    "library-top-action.v2 distinct_creature_powers supports only unqualified creature spell queries",
                ));
            }
            ActionPermissionRule::LibraryTopCreatureSpellDistinctPowers
        }
        "minimum_spell_mana_value" => {
            if !has_only_unqualified_land || !has_only_unqualified_nonland {
                return Err(LoweringError::native(
                    "library-top-action.v2 minimum_spell_mana_value supports only unqualified land and nonland spell queries",
                ));
            }
            let minimum = handler["minimum_spell_mana_value"]
                .as_u64()
                .and_then(|v| u32::try_from(v).ok())
                .filter(|&v| v > 0)
                .ok_or_else(|| {
                    LoweringError::native(
                        "library-top-action.v2 minimum_spell_mana_value requires a positive u32 minimum",
                    )
                })?;
            ActionPermissionRule::LibraryTopLandAndMinManaValueSpell { minimum }
        }
        "artifact_or_colorless_spell" => {
            let valid_spells = spells.len() == 2
                && is_unqualified_nonland_spell_query(&spells[0], Some("artifact"))
                && is_colorless_nonland_spell_query(&spells[1]);
            if !lands.is_empty() || !valid_spells {
                return Err(LoweringError::native(
                    "library-top-action.v2 artifact_or_colorless_spell supports only artifact + colorless nonland queries",
                ));
            }
            ActionPermissionRule::LibraryTopArtifactOrColorlessSpell
        }
        "chosen_creature_type" => {
            if !lands.is_empty() || !has_only_creature_spell {
                return Err(LoweringError::native(
                    "library-top-action.v2 chosen_creature_type supports only unqualified creature spell queries",
                ));
            }
            ActionPermissionRule::LibraryTopChosenCreatureTypeSpell
        }
        "attached_to_creature" => {
            if lands.is_empty() && has_only_creature_spell {
                ActionPermissionRule::LibraryTopCreatureSpellWhenAttachedToCreature
            } else if has_only_unqualified_land && has_only_unqualified_nonland {
                ActionPermissionRule::LibraryTopAnyWhenAttachedToCreature
            } else {
                return Err(LoweringError::native(
                    "library-top-action.v2 attached_to_creature query shape is outside the closed family",
                ));
            }
        }
        "source_attacked_this_turn" => {
            if !has_only_unqualified_land || !has_only_unqualified_nonland {
                return Err(LoweringError::native(
                    "library-top-action.v2 source_attacked_this_turn supports only unqualified land and nonland spell queries",
                ));
            }
            ActionPermissionRule::LibraryTopAnyWhenSourceAttackedThisTurn
        }
        "controller_cast_this_turn" => {
            if !has_only_unqualified_land || !has_only_unqualified_nonland {
                return Err(LoweringError::native(
                    "library-top-action.v2 controller_cast_this_turn supports only unqualified land and nonland spell queries",
                ));
            }
            ActionPermissionRule::LibraryTopAnyWhenControllerCastThisTurn
        }
        _ => return Ok(None),
    };
    Ok(Some(rule))
}

#[cfg(test)]
mod tests {
    use super::*;
    use np_lowering_input::input::{CardProgram, CardRecord};
    use serde_json::json;

    fn dummy_fixture() -> (CardRecord, CardProgram) {
        let record: CardRecord = serde_json::from_value(json!({
            "oracle_id": "00000000-0000-0000-0000-000000000001",
            "name": "Test Permanent",
            "type_line": "Artifact",
            "commander_legal": true,
            "faces": [],
            "oracle_text": ""
        }))
        .unwrap();
        let program: CardProgram = serde_json::from_value(json!({
            "oracle_id": "00000000-0000-0000-0000-000000000001",
            "compiler_version": "oracle-ir-v1301",
            "trust_level": "trusted",
            "requires_arbiter": false,
            "abilities": [],
            "residuals": [],
            "faces": [],
            "oracle_source_hash": "test",
            "rulings_source_hash": "test",
            "fingerprint": "test"
        }))
        .unwrap();
        (record, program)
    }

    fn static_ability(caps: &[&str], handler: Value) -> AbilityIR {
        serde_json::from_value(json!({
            "key": "00000000-0000-0000-0000-000000000001:static:front:n1",
            "ability_id": "static:front:n1",
            "face_id": "front",
            "event": "action.permission",
            "active_zone": "battlefield",
            "handlers": [handler],
            "effects": [],
            "coverage": ["generated_oracle_ir", "runtime_static_handler"],
            "capability_dependencies": caps
        }))
        .unwrap()
    }

    #[test]
    fn lowers_all_four_v1_action_permission_rules() {
        let (record, program) = dummy_fixture();
        let ctx = LoweringContext::new(&record, &program, 6);
        let cases = [
            (
                HANDLER_FOREST_PLAY_OWN_GRAVEYARD,
                CAP_FOREST_PLAY_OWN_GRAVEYARD,
                "forest_play_from_own_graveyard",
                ActionPermissionRule::ForestPlayOwnGraveyard,
            ),
            (
                HANDLER_ACTIVATE_CONTROLLED_CREATURE_AS_HASTE,
                CAP_ACTIVATE_CREATURE_AS_HASTE,
                "activate_controlled_creature_as_haste",
                ActionPermissionRule::ActivateControlledCreatureAsHaste,
            ),
            (
                HANDLER_CONTROLLED_PLANESWALKER_LOYALTY_TWICE,
                CAP_CONTROLLED_LOYALTY_TWICE,
                "activate_controlled_loyalty_twice",
                ActionPermissionRule::ActivateControlledLoyaltyTwice,
            ),
            (
                HANDLER_SELF_LOYALTY_INSTANT,
                CAP_SELF_LOYALTY_INSTANT,
                "activate_source_loyalty_at_instant",
                ActionPermissionRule::ActivateSourceLoyaltyAtInstant,
            ),
        ];
        for (handler_id, cap, perm, expected) in cases {
            let ab = static_ability(
                &[cap],
                json!({
                    "event": "action.permission",
                    "handler_id": handler_id,
                    "permission": perm,
                    "schema_version": 1,
                }),
            );
            assert_eq!(
                lower_action_permission_rule(&ctx, &ab).unwrap(),
                Some(AbilityKind::ActionPermissionRule { rule: expected }),
            );
        }
    }

    #[test]
    fn lowers_entered_self_loyalty_instant_v1_and_rejects_bad_permission() {
        let (record, program) = dummy_fixture();
        let ctx = LoweringContext::new(&record, &program, 6);
        let ok = static_ability(
            &[CAP_SELF_LOYALTY_INSTANT],
            json!({
                "event": "action.permission",
                "handler_id": HANDLER_ENTERED_SELF_LOYALTY_INSTANT,
                "permission": "activate_entered_source_loyalty_at_instant",
                "schema_version": 1,
            }),
        );
        assert_eq!(
            lower_action_permission_rule(&ctx, &ok).unwrap(),
            Some(AbilityKind::ActionPermissionRule {
                rule: ActionPermissionRule::ActivateEnteredSourceLoyaltyAtInstant,
            }),
        );
        let bad = static_ability(
            &[CAP_SELF_LOYALTY_INSTANT],
            json!({
                "event": "action.permission",
                "handler_id": HANDLER_ENTERED_SELF_LOYALTY_INSTANT,
                "permission": "activate_source_loyalty_at_instant",
                "schema_version": 1,
            }),
        );
        assert!(lower_action_permission_rule(&ctx, &bad).is_err());
    }

    #[test]
    fn lowers_opponent_more_lands_v2_and_skips_other_qualifiers() {
        let (record, program) = dummy_fixture();
        let ctx = LoweringContext::new(&record, &program, 6);
        let land_query = json!({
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
            "types_all": ["land"],
            "types_any": [],
            "zones": []
        });
        let ab = static_ability(
            &[CAP_LIBRARY_TOP_QUALIFIED, CAP_LIBRARY_TOP_STATIC],
            json!({
                "event": "action.permission",
                "handler_id": HANDLER_LIBRARY_TOP_ACTION_V2,
                "land_queries": [land_query],
                "qualifier": "opponent_more_lands",
                "schema_version": 2,
                "spell_queries": [],
            }),
        );
        assert_eq!(
            lower_action_permission_rule(&ctx, &ab).unwrap(),
            Some(AbilityKind::ActionPermissionRule {
                rule: ActionPermissionRule::LibraryTopLandPlayOpponentMoreLands,
            }),
        );

        let other = static_ability(
            &[CAP_LIBRARY_TOP_QUALIFIED, CAP_LIBRARY_TOP_STATIC],
            json!({
                "event": "action.permission",
                "handler_id": HANDLER_LIBRARY_TOP_ACTION_V2,
                "land_queries": [],
                "qualifier": "power_four_haste",
                "schema_version": 2,
                "spell_queries": [],
            }),
        );
        assert_eq!(lower_action_permission_rule(&ctx, &other).unwrap(), None);
    }

    #[test]
    fn lowers_all_supported_library_top_v2_qualifiers_and_rejects_malformed() {
        let (record, program) = dummy_fixture();
        let ctx = LoweringContext::new(&record, &program, 6);
        let base_query = |types_all: Value, excluded_types: Value| {
            json!({
                "colors_all": [],
                "colors_any": [],
                "controller": null,
                "exclude_ref": null,
                "excluded_types": excluded_types,
                "include_phased_out": false,
                "keywords_all": [],
                "known_to_actor": null,
                "owner": null,
                "subtypes_all": [],
                "supertypes_all": [],
                "tapped": null,
                "token": null,
                "types_all": types_all,
                "types_any": [],
                "zones": []
            })
        };
        let land_q = base_query(json!(["land"]), json!([]));
        let nonland_q = base_query(json!([]), json!(["land"]));
        let creature_q = base_query(json!(["creature"]), json!(["land"]));
        let artifact_q = base_query(json!(["artifact"]), json!(["land"]));
        let colorless_q = json!({
            "colorless": true,
            "colors_all": [],
            "colors_any": [],
            "controller": null,
            "exclude_ref": null,
            "excluded_subtypes": [],
            "excluded_types": ["land"],
            "include_phased_out": false,
            "keywords_all": [],
            "known_to_actor": null,
            "owner": null,
            "state_predicate": null,
            "subtypes_all": [],
            "subtypes_any": [],
            "supertypes_all": [],
            "tapped": null,
            "token": null,
            "types_all": [],
            "types_any": [],
            "zones": []
        });

        let cases = [
            (
                vec![
                    CAP_LIBRARY_TOP_QUALIFIED,
                    CAP_LIBRARY_TOP_STATIC,
                    CAP_DISTINCT_PUBLIC_CHAR_COUNT,
                    CAP_PUBLIC_CHAR_AGGREGATE,
                ],
                json!({
                    "event": "action.permission",
                    "handler_id": HANDLER_LIBRARY_TOP_ACTION_V2,
                    "land_queries": [],
                    "qualifier": "distinct_creature_powers",
                    "schema_version": 2,
                    "spell_queries": [creature_q.clone()],
                }),
                ActionPermissionRule::LibraryTopCreatureSpellDistinctPowers,
            ),
            (
                vec![
                    CAP_LIBRARY_TOP_MANA_VALUE,
                    CAP_LIBRARY_TOP_QUALIFIED,
                    CAP_LIBRARY_TOP_STATIC,
                ],
                json!({
                    "event": "action.permission",
                    "handler_id": HANDLER_LIBRARY_TOP_ACTION_V2,
                    "land_queries": [land_q.clone()],
                    "minimum_spell_mana_value": 4,
                    "qualifier": "minimum_spell_mana_value",
                    "schema_version": 2,
                    "spell_queries": [nonland_q.clone()],
                }),
                ActionPermissionRule::LibraryTopLandAndMinManaValueSpell { minimum: 4 },
            ),
            (
                vec![CAP_LIBRARY_TOP_QUALIFIED, CAP_LIBRARY_TOP_STATIC],
                json!({
                    "event": "action.permission",
                    "handler_id": HANDLER_LIBRARY_TOP_ACTION_V2,
                    "land_queries": [],
                    "qualifier": "artifact_or_colorless_spell",
                    "schema_version": 2,
                    "spell_queries": [artifact_q, colorless_q],
                }),
                ActionPermissionRule::LibraryTopArtifactOrColorlessSpell,
            ),
            (
                vec![CAP_LIBRARY_TOP_QUALIFIED, CAP_LIBRARY_TOP_STATIC],
                json!({
                    "event": "action.permission",
                    "handler_id": HANDLER_LIBRARY_TOP_ACTION_V2,
                    "land_queries": [],
                    "qualifier": "chosen_creature_type",
                    "schema_version": 2,
                    "spell_queries": [creature_q.clone()],
                }),
                ActionPermissionRule::LibraryTopChosenCreatureTypeSpell,
            ),
            (
                vec![CAP_LIBRARY_TOP_QUALIFIED, CAP_LIBRARY_TOP_STATIC],
                json!({
                    "event": "action.permission",
                    "handler_id": HANDLER_LIBRARY_TOP_ACTION_V2,
                    "land_queries": [],
                    "qualifier": "attached_to_creature",
                    "schema_version": 2,
                    "spell_queries": [creature_q],
                }),
                ActionPermissionRule::LibraryTopCreatureSpellWhenAttachedToCreature,
            ),
            (
                vec![CAP_LIBRARY_TOP_QUALIFIED, CAP_LIBRARY_TOP_STATIC],
                json!({
                    "event": "action.permission",
                    "handler_id": HANDLER_LIBRARY_TOP_ACTION_V2,
                    "land_queries": [land_q.clone()],
                    "qualifier": "attached_to_creature",
                    "schema_version": 2,
                    "spell_queries": [nonland_q.clone()],
                }),
                ActionPermissionRule::LibraryTopAnyWhenAttachedToCreature,
            ),
            (
                vec![
                    CAP_LIBRARY_TOP_QUALIFIED,
                    CAP_LIBRARY_TOP_STATIC,
                    CAP_LIBRARY_TOP_TURN_HISTORY,
                ],
                json!({
                    "event": "action.permission",
                    "handler_id": HANDLER_LIBRARY_TOP_ACTION_V2,
                    "land_queries": [land_q.clone()],
                    "qualifier": "source_attacked_this_turn",
                    "schema_version": 2,
                    "spell_queries": [nonland_q.clone()],
                }),
                ActionPermissionRule::LibraryTopAnyWhenSourceAttackedThisTurn,
            ),
            (
                vec![
                    CAP_HISTORY_FIXED_PUBLIC_QUERY,
                    CAP_LIBRARY_TOP_QUALIFIED,
                    CAP_LIBRARY_TOP_STATIC,
                    CAP_LIBRARY_TOP_TURN_HISTORY,
                    CAP_PERMANENT_CLASS_FIXED_LIFECYCLE,
                ],
                json!({
                    "event": "action.permission",
                    "handler_id": HANDLER_LIBRARY_TOP_ACTION_V2,
                    "land_queries": [land_q.clone()],
                    "qualifier": "controller_cast_this_turn",
                    "schema_version": 2,
                    "spell_queries": [nonland_q.clone()],
                }),
                ActionPermissionRule::LibraryTopAnyWhenControllerCastThisTurn,
            ),
        ];

        for (caps, handler, expected) in cases {
            let ab = static_ability(&caps, handler);
            assert_eq!(
                lower_action_permission_rule(&ctx, &ab).unwrap(),
                Some(AbilityKind::ActionPermissionRule { rule: expected }),
            );
        }

        let bad_zero_mv = static_ability(
            &[
                CAP_LIBRARY_TOP_MANA_VALUE,
                CAP_LIBRARY_TOP_QUALIFIED,
                CAP_LIBRARY_TOP_STATIC,
            ],
            json!({
                "event": "action.permission",
                "handler_id": HANDLER_LIBRARY_TOP_ACTION_V2,
                "land_queries": [land_q],
                "minimum_spell_mana_value": 0,
                "qualifier": "minimum_spell_mana_value",
                "schema_version": 2,
                "spell_queries": [nonland_q],
            }),
        );
        assert!(lower_action_permission_rule(&ctx, &bad_zero_mv).is_err());
    }

    #[test]
    fn rejects_wrong_zone_and_skips_pre_v6() {
        let (record, program) = dummy_fixture();
        let mut ab = static_ability(
            &[CAP_FOREST_PLAY_OWN_GRAVEYARD],
            json!({
                "event": "action.permission",
                "handler_id": HANDLER_FOREST_PLAY_OWN_GRAVEYARD,
                "permission": "forest_play_from_own_graveyard",
                "schema_version": 1,
            }),
        );
        let ctx_v5 = LoweringContext::new(&record, &program, 5);
        assert_eq!(lower_action_permission_rule(&ctx_v5, &ab).unwrap(), None);
        ab.active_zone = "hand".into();
        let ctx_v6 = LoweringContext::new(&record, &program, 6);
        assert!(lower_action_permission_rule(&ctx_v6, &ab).is_err());
    }
}
