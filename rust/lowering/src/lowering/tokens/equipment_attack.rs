//! Executable attack text printed on an Equipment token rather than its creator.

use serde_json::{Value, json};

use _np_rules_native::game::artifacts::object_predicate::ControllerSeatBinding;
use _np_rules_native::game::artifacts::{AbilityDefinition, AbilityKind, CardType, ObjectPredicate, Operation, TargetRequirement, TriggerEvent};
use _np_rules_native::game::events::{AttackSubject, Cardinality, SourceRoster, Subscription, Timing};
use _np_rules_native::game::state::Zone;

use crate::lowering::context::{LoweringError, LoweringResult};
use crate::lowering::input::AbilityIR;

const LABEL: &str = "Whenever equipped creature attacks, tap target creature defending player controls.";

pub(super) fn references_child(raw: &Value, child: &AbilityIR) -> bool {
    let Some([_, trigger, duplicate, equip]) = raw.pointer("/characteristics/ability_fragments")
        .and_then(Value::as_array).map(Vec::as_slice) else { return false; };
    if child.event == "creature.attacks" {
        trigger["kind"] == "granted_triggered" && trigger["value"]["semantic_key"] == child.key
            && *duplicate == json!({"kind":"static_component","value":{"schema_version":1,"semantic_key":child.key}})
    } else {
        child.event == "activate" && equip["kind"] == "granted_activated" && equip["value"]["semantic_key"] == child.key
    }
}

pub(super) fn lower(id: &str, child: &AbilityIR, trigger: &Value, duplicate: &Value) -> LoweringResult<AbilityDefinition> {
    let invalid = || LoweringError::native("Equipment token attack must target a creature controlled by its actual defending player");
    if child.event != "creature.attacks" || child.active_zone != "battlefield" || child.requires_arbiter
        || child.trust_level != "trusted" || !child.handlers.is_empty() || !child.modes.is_empty()
        || child.destination.is_some() || child.cost_schema.is_some() || child.trigger_limit.is_some()
        || child.provenance["granted_only"] != true || child.template_id() != Some("fixed-typed-effect-public-attack-trigger-v1")
        || child.event_condition != Some(json!({"field":"source_attachment_target_ref","op":"eq","value":"$context.card"}))
        || child.target_schema != Some(json!({"categories":["permanent"],"controller_seat":"$context.defending_player",
            "count":1,"types_any":["creature"],"zones":["battlefield"]}))
        || child.effects != [json!({"op":"tap","card":"$target.0"})]
        || *trigger != json!({"kind":"granted_triggered","value":{"ability_id":child.ability_id,
            "event":"creature.attacks","label":LABEL,"schema_version":1,"semantic_key":child.key}})
        || *duplicate != json!({"kind":"static_component","value":{"schema_version":1,"semantic_key":child.key}})
        || !["attachment.reference.current_or_lki","permanent.tap.effect","target.revalidate_resolution",
            "trigger.effect.fixed_event","trigger.event.normalized_public_action","trigger.placement.apnap"]
            .iter().all(|cap| child.has_capability(cap))
    {
        return Err(invalid());
    }
    Ok(crate::lowering::make_ability(format!("{id}:attack:2"), AbilityKind::Triggered {
        event: TriggerEvent::Subscription(Subscription {
            source: SourceRoster::Battlefield, cardinality: Cardinality::EachMember, limit: None, intervening: None,
            timing: Timing::Attack { subject: AttackSubject::SealedAttachedCreature },
        }),
    }, vec![TargetRequirement::Object { predicate: ObjectPredicate {
        zones: vec![Zone::Battlefield], types_all: vec![CardType::Creature],
        controller_seat: Some(ControllerSeatBinding::DefendingPlayer), ..Default::default()
    }}], vec![Operation::TapTarget { target: 0 }], None, vec![], None))
}
