use serde_json::{Value, json};

use crate::lowering::context::{LoweringContext, LoweringError, LoweringResult};
use crate::lowering::input::AbilityIR;
use _np_rules_native::game::artifacts::{AbilityKind, CardType, cast_permissions::CascadeGrant};

const HANDLER: &str = "rule.spell.cascade.battlefield-grant.v1";
const EVENT: &str = "spell.cast.keyword.grant";

pub(crate) fn lower(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
) -> LoweringResult<Option<AbilityKind>> {
    use super::{
        char_slice, closed_carrier, source_span, validate_complete_card_carrier,
        verify_front_source_line, without_parenthetical_reminder,
    };
    let invalid = || LoweringError::native("Cascade grant differs from its verified source clause");
    if ctx.schema_version < 6 || !ability.modes.is_empty() {
        return Err(invalid());
    }
    let Some(raw) = closed_carrier(
        ability,
        &[HANDLER],
        Some(EVENT),
        Some("battlefield"),
        &[
            "continuous.ability.battlefield_cascade_grant",
            "trigger.keyword.cascade",
        ],
    )?
    else {
        return Ok(None);
    };
    validate_complete_card_carrier(
        raw,
        &[
            "event",
            "handler_id",
            "schema_version",
            "requires_complete_card_program",
            "grant",
        ],
        HANDLER,
        EVENT,
        "Battlefield Cascade grant",
    )?;
    let (start, end, line) = source_span(ability).ok_or_else(invalid)?;
    let face = ctx.face.ok_or_else(invalid)?;
    let printed = char_slice(&face.oracle_text, start, end).ok_or_else(invalid)?;
    verify_front_source_line(ctx, ability, line, printed, "Battlefield Cascade grant")?;
    let grant = raw["grant"].as_object().ok_or_else(invalid)?;
    let mut expected_pred = json!({
        "colors_all": [], "colors_any": [], "controller": null, "exclude_ref": null,
        "excluded_types": [], "include_phased_out": false, "keywords_all": [],
        "known_to_actor": null, "owner": null, "subtypes_all": [], "supertypes_all": [],
        "tapped": null, "token": null, "types_all": [], "types_any": [], "zones": [],
    });
    let mut expected = json!({"instances":1,"minimum_mana_value":null,"origin":null});
    let rule = match without_parenthetical_reminder(printed).trim() {
        "Commander spells you cast have cascade." => {
            let defaults = json!({
                "colorless":null,"commander":true,"excluded_controllers":[],"excluded_subtypes":[],
                "keywords_none":[],"minimum_color_count":null,"state_predicate":null,"subtypes_any":[],
            });
            expected_pred
                .as_object_mut()
                .unwrap()
                .extend(defaults.as_object().unwrap().clone());
            CascadeGrant::Commander
        }
        "Sliver spells you cast have cascade." => {
            expected_pred["subtypes_all"] = json!(["sliver"]);
            CascadeGrant::Subtype {
                subtype: "sliver".into(),
            }
        }
        "Instant and sorcery spells you cast from your hand have cascade." => {
            expected_pred["types_any"] = json!(["instant", "sorcery"]);
            expected["origin"] = json!("hand");
            CascadeGrant::HandTypes {
                types: vec![CardType::Instant, CardType::Sorcery],
            }
        }
        "Enchantment spells you cast from your hand have cascade." => {
            expected_pred["types_all"] = json!(["enchantment"]);
            expected["origin"] = json!("hand");
            CascadeGrant::HandTypes {
                types: vec![CardType::Enchantment],
            }
        }
        "Spells you cast with mana value 6 or greater have cascade." => {
            expected["minimum_mana_value"] = json!(6);
            CascadeGrant::ManaValue { minimum: 6 }
        }
        "Colorless spells you cast from your hand with mana value 7 or greater have \"Cascade, cascade.\"" =>
        {
            expected["instances"] = json!(2);
            expected["minimum_mana_value"] = json!(7);
            expected["origin"] = json!("hand");
            let defaults = json!({
                "colorless":true,"excluded_controllers":[],"excluded_subtypes":[],
                "keywords_none":[],"minimum_color_count":null,"state_predicate":null,"subtypes_any":[],
            });
            expected_pred
                .as_object_mut()
                .unwrap()
                .extend(defaults.as_object().unwrap().clone());
            CascadeGrant::ColorlessHand {
                minimum: 7,
                instances: 2,
            }
        }
        "The first spell you cast each turn has cascade." => {
            expected["first_cast"] = Value::Bool(true);
            CascadeGrant::FirstSpell
        }
        "The first spell you cast from exile each turn has cascade." => {
            expected["first_exile_cast"] = Value::Bool(true);
            expected["origin"] = json!("exile");
            CascadeGrant::FirstFromExile
        }
        "The first spell you cast each turn that mana from a Treasure was spent to cast has cascade." =>
        {
            expected["first_treasure_cast"] = Value::Bool(true);
            CascadeGrant::FirstTreasureFunded
        }
        _ => return Err(invalid()),
    };
    expected["predicate"] = expected_pred;
    if expected.as_object() != Some(grant) || !rule.validate() {
        return Err(invalid());
    }
    Ok(Some(AbilityKind::CascadeGrant { rule }))
}
