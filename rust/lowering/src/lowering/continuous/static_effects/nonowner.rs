//! Additive characteristics for creatures the source controller controls but does not own.

use serde_json::Value;

use _np_rules_native::game::artifacts::continuous::{AttachedFormChange, RecipientBinding};
use _np_rules_native::game::artifacts::{AbilityKind, CardType, ControllerRelation, Keyword, ObjectPredicate};
use _np_rules_native::game::layers::Modifier;
use _np_rules_native::game::state::Zone;

use crate::lowering::context::{LoweringContext, LoweringError, LoweringResult};
use crate::lowering::input::AbilityIR;
use crate::lowering::predicates::lower_object_predicate_ext;

use super::super::common::{ContinuousQualifiers, build_envelope, require_capabilities, require_handler, require_static_shell};
use super::super::EVENT_EVALUATE;

const HANDLER: &str = "continuous.characteristics.nonowner-creature-modifier.v1";

pub(crate) fn lower(ctx: &LoweringContext<'_>, ability: &AbilityIR) -> LoweringResult<Option<AbilityKind>> {
    let [descriptor] = ability.handlers.as_slice() else { return Ok(None); };
    if descriptor["handler_id"] != HANDLER { return Ok(None); }
    let invalid = || LoweringError::native("nonowner modifier requires the exact controlled nonowned battlefield creature cohort");
    if ctx.schema_version != 6 || ability.template_id() != Some("static-nonowner-creature-modifier-v1") {
        return Err(invalid());
    }
    require_static_shell(ability, EVENT_EVALUATE)?;
    require_capabilities(ability, &[
        "continuous.characteristics.fixed_nonowner_creature_modifier",
        "continuous.characteristics.fixed_public_setting",
        "state_query.permanent.controlled_by_nonowner",
        "combat.block.menace", "combat.damage.assignment.deathtouch", "damage.result.deathtouch",
    ])?;
    let raw = require_handler(descriptor, HANDLER, 1, EVENT_EVALUATE,
        &["event", "handler_id", "schema_version", "modifier", "predicate"])?;
    let predicate = lower_object_predicate_ext(&raw["predicate"], Some(&[Zone::Battlefield]),
        None, None, ctx.schema_version, false, false, false)?;
    if predicate != (ObjectPredicate {
        zones: vec![Zone::Battlefield], types_all: vec![CardType::Creature],
        controlled_by_nonowner: true, ..Default::default()
    }) || raw["modifier"] != modifier_wire() {
        return Err(invalid());
    }
    build_envelope(ctx, RecipientBinding::Battlefield {
        predicate: ObjectPredicate { controller: ControllerRelation::ContextController, ..predicate },
    }, Modifier { power: 2, toughness: 2, keywords: vec![Keyword::Menace, Keyword::Deathtouch],
        ..Default::default()
    }, ContinuousQualifiers {
        form_changes: vec![AttachedFormChange::AddCreatureSubtype { subtype: "pirate".into() }],
        ..Default::default()
    }).map(Some)
}

fn modifier_wire() -> Value {
    serde_json::json!({
        "add_abilities":["Menace","Deathtouch"],"add_ability_fragments":[],"add_rules_text":[],
        "base_power":null,"base_toughness":null,"color_operations":[],"power":2,
        "quantity":null,"quantity_power":0,"quantity_toughness":0,"remove_abilities":[],
        "remove_all_abilities":false,"toughness":2,
        "type_operations":[{"field":"subtypes","op":"add_types","values":["Pirate"]}]
    })
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::lowering::input::{CardProgram, CardRecord};
    use serde_json::json;

    #[test]
    fn nonowner_creature_modifier_rejects_losing_the_owner_test_or_replacing_subtypes() {
        let record = CardRecord::default();
        let program = CardProgram::default();
        let ability: AbilityIR = serde_json::from_value(json!({
            "event":EVENT_EVALUATE,"active_zone":"battlefield","trust_level":"trusted",
            "capability_dependencies":[
                "continuous.characteristics.fixed_nonowner_creature_modifier",
                "continuous.characteristics.fixed_public_setting",
                "state_query.permanent.controlled_by_nonowner","combat.block.menace",
                "combat.damage.assignment.deathtouch","damage.result.deathtouch"
            ],
            "provenance":{"template_id":"static-nonowner-creature-modifier-v1"},
            "handlers":[{"event":EVENT_EVALUATE,"handler_id":HANDLER,"schema_version":1,
                "modifier":modifier_wire(),
                "predicate":{"zones":["battlefield"],"types_all":["creature"],"controlled_by_nonowner":true}}]
        })).unwrap();
        let check = |ability: &AbilityIR| {
            let ctx = LoweringContext::new(&record, &program, 6);
            lower(&ctx, ability)
        };
        assert!(matches!(check(&ability), Ok(Some(AbilityKind::QualifiedContinuous { modifier }))
            if modifier.base.recipients.predicate().controller == ControllerRelation::ContextController
                && modifier.base.recipients.predicate().controlled_by_nonowner));
        let mut other = ability.clone();
        other.handlers[0]["predicate"]["controlled_by_nonowner"] = false.into();
        assert!(check(&other).is_err());
        let mut other = ability;
        other.handlers[0]["modifier"]["type_operations"][0]["op"] = "set_types".into();
        assert!(check(&other).is_err());
    }
}
