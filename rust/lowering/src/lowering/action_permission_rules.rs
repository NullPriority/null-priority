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

use _np_rules_native::game::artifacts::AbilityKind;
use _np_rules_native::game::effects::action_permission_rules::{
    ActionPermissionRule, HANDLER_ACTIVATE_CONTROLLED_CREATURE_AS_HASTE,
    HANDLER_CONTROLLED_PLANESWALKER_LOYALTY_TWICE, HANDLER_FOREST_PLAY_OWN_GRAVEYARD,
    HANDLER_LIBRARY_TOP_ACTION_V2, HANDLER_SELF_LOYALTY_INSTANT,
};
use serde_json::Value;

use super::context::{LoweringContext, LoweringError, LoweringResult};
use super::input::AbilityIR;

const EVENT_ACTION_PERMISSION: &str = "action.permission";
const CAP_FOREST_PLAY_OWN_GRAVEYARD: &str = "land.play.from_own_graveyard";
const CAP_ACTIVATE_CREATURE_AS_HASTE: &str = "activation.permission.controlled_creature_as_haste";
const CAP_CONTROLLED_LOYALTY_TWICE: &str =
    "activation.permission.controlled_planeswalker_loyalty_twice";
const CAP_SELF_LOYALTY_INSTANT: &str = "activation.permission.self_loyalty_instant";
const CAP_LIBRARY_TOP_QUALIFIED: &str = "library.action.top.qualified";
const CAP_LIBRARY_TOP_STATIC: &str = "library.action.top.static";

const PERMISSION_KEYS: &[&str] = &["event", "handler_id", "permission", "schema_version"];
const LIBRARY_TOP_V2_KEYS: &[&str] = &[
    "event",
    "handler_id",
    "land_queries",
    "qualifier",
    "schema_version",
    "spell_queries",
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
    // Leave other library-top-action.v2 qualifiers (which require top-of-library
    // spell cast origin support) unlowered so they fail closed honestly.
    if handler.get("qualifier").and_then(Value::as_str) != Some("opponent_more_lands") {
        return Ok(None);
    }
    require_battlefield_static_shell(ability, HANDLER_LIBRARY_TOP_ACTION_V2)?;
    require_exact_capabilities(
        ability,
        &[CAP_LIBRARY_TOP_QUALIFIED, CAP_LIBRARY_TOP_STATIC],
        HANDLER_LIBRARY_TOP_ACTION_V2,
    )?;
    if !has_exact_keys(handler, LIBRARY_TOP_V2_KEYS)
        || handler["schema_version"].as_u64() != Some(2)
        || handler["event"].as_str() != Some(EVENT_ACTION_PERMISSION)
        || handler["handler_id"].as_str() != Some(HANDLER_LIBRARY_TOP_ACTION_V2)
        || handler["qualifier"].as_str() != Some("opponent_more_lands")
    {
        return Err(LoweringError::native(
            "library-top-action.v2 opponent_more_lands requires a closed v2 carrier",
        ));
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
    if !spells.is_empty() || lands.len() != 1 || !is_unqualified_land_query(&lands[0]) {
        return Err(LoweringError::native(
            "library-top-action.v2 opponent_more_lands supports only unqualified land queries",
        ));
    }
    Ok(Some(
        ActionPermissionRule::LibraryTopLandPlayOpponentMoreLands,
    ))
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::lowering::input::{CardProgram, CardRecord};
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
                "qualifier": "distinct_creature_powers",
                "schema_version": 2,
                "spell_queries": [],
            }),
        );
        assert_eq!(lower_action_permission_rule(&ctx, &other).unwrap(), None);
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
