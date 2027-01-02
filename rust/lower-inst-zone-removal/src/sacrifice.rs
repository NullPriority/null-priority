//! Closed lowering helpers for `sacrifice`, `sacrifice_all`, and `edict`
//! (split from `w9_bounce_exile_destroy.rs`).

#[allow(unused_imports)]
use np_card_program::OperationValidateExt;
use serde_json::{Map, Value};

use np_card_program::artifacts::action_targets::TargetRequirement;
use np_card_program::artifacts::instruction::Operation;
use np_card_program::artifacts::TokenDefinition;

use np_lowering_input::context::{
    LoweringContext, LoweringResult, err,
    require_exact_keys_for_op as require_exact_keys,
};

use crate::destruction::{is_source_binding, req_str};

use np_card_program::artifacts::action_targets::{TargetCount, TargetGroup, TargetGroupId};
use np_card_program::artifacts::recipient::RegenerationPolicy;

pub fn verse_destruction(
    ability: &np_lowering_input::input::AbilityIR,
) -> LoweringResult<(TargetGroup, RegenerationPolicy)> {
    use np_card_program::artifacts::{CardType, ManaColor, ObjectPredicate};
    use np_game_types::object::Zone;
    use serde_json::json;
    let invalid = || err("unsupported verse sacrifice destruction envelope");
    let [effect] = ability.effects.as_slice() else { return Err(invalid()) };
    let spec = &effect["verse_counter_sacrifice_spec"];
    let mode = spec["mode"].as_str().ok_or_else(invalid)?;
    let (types, labels, price, color, generic, regen) = match mode {
        "destroy_lands" => (vec![CardType::Land], json!(["land"]), "{R}", "R", 0, RegenerationPolicy::Allowed),
        "destroy_artifacts_or_enchantments" => (vec![CardType::Artifact, CardType::Enchantment],
            json!(["artifact","enchantment"]), "{W}", "W", 0, RegenerationPolicy::Allowed),
        "destroy_nonblack_no_regen" => (vec![CardType::Creature], json!(["creature"]),
            "{1}{B}", "B", 1, RegenerationPolicy::Prohibited),
        _ => return Err(invalid()),
    };
    let mut schema = json!({
        "categories":["permanent"], "zones":["battlefield"], "types_any":labels,
        "count_parameter":{"parameter":"x","schema_version":1,"selection":"up_to"}
    });
    let mut mana = json!({"GENERIC":generic,"W":0,"U":0,"B":0,"R":0,"G":0,"C":0});
    mana[color] = json!(1);
    let mut predicate = ObjectPredicate {
        zones:vec![Zone::Battlefield], types_any:types, ..Default::default()
    };
    if regen == RegenerationPolicy::Prohibited {
        schema["colors_none"] = json!(["B"]);
        if !ability.has_capability("permanent.destroy.regeneration_prohibition") {
            return Err(invalid());
        }
        predicate.colors_none.push(ManaColor::Black);
    }
    let template = format!("verse-counter-sac-{}-v1", mode.replace('_', "-"));
    if effect != &json!({
        "op":"verse_counter_sacrifice_resolve", "verse_counter_sacrifice_version":1,
        "verse_counter_sacrifice_spec":{"counter_kind":"verse","mana_cost":price,
            "mode":mode,"requires_sacrifice":true}
    }) || ability.template_id() != Some(template.as_str())
        || ability.event != "activate" || ability.active_zone != "battlefield"
        || ability.trust_level != "trusted" || ability.requires_arbiter
        || ability.target_schema.as_ref() != Some(&schema)
        || ability.handlers.len() != 1 || ability.handlers[0]["handler_id"] != "activation.catalog.pinned.v1"
        || !ability.cost_schema.as_ref().is_some_and(|cost| cost["sacrifice_source"] == true
            && cost["tap_source"] == false && cost["mana"] == mana)
        || !["activation.source_zone_change.fixed","cost.sacrifice.fixed_source_resolution",
            "permanent.destroy.effect","permanent.destroy.fixed_set","zone.change.destination_replacement"]
            .iter().all(|cap| ability.has_capability(cap))
    {
        return Err(invalid());
    }
    Ok((TargetGroup::new(TargetGroupId(0), TargetRequirement::Object {predicate},
        TargetCount::UpToSourceVerse), regen))
}

/// The ordinary activation owner checks the pinned price. This node binds
/// only the private, controller-chosen discard to the source payment receipt.
pub fn lower_verse_sacrifice(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    use np_card_program::artifacts::ObjectPredicate;
    use np_card_program::artifacts::instruction::{
        HandChooser, HandInspectionAction, HandInspectionTarget, HandVisibility,
    };
    use np_game_types::object::Zone;
    use serde_json::json;
    ctx.require_version(6, "verse sacrifice")?;
    let ability = ctx.current_ability.ok_or_else(|| err("missing verse activation"))?;
    let expected = json!({
        "op":"verse_counter_sacrifice_resolve", "verse_counter_sacrifice_version":1,
        "verse_counter_sacrifice_spec":{
            "counter_kind":"verse","mana_cost":"{B}","mode":"look_hand_discard_up_to",
            "requires_sacrifice":true
        }
    });
    if map != expected.as_object().unwrap()
        || ability.template_id() != Some("verse-counter-sac-look-hand-discard-up-to-v1")
        || ability.active_zone != "battlefield" || ability.event != "activate"
        || ability.trust_level != "trusted" || ability.requires_arbiter
        || ability.effects.as_slice() != [expected]
        || ability.handlers.len() != 1
        || ability.handlers[0]["handler_id"] != "activation.catalog.pinned.v1"
        || !["activation.source_zone_change.fixed", "choice.target_hand.selected_reveal_discard",
            "cost.sacrifice.fixed_source_resolution"].iter().all(|cap| ability.has_capability(cap))
        || targets != [TargetRequirement::OpponentPlayer]
        || !ability.cost_schema.as_ref().is_some_and(|price| {
            price["sacrifice_source"] == true && price["tap_source"] == false
                && price["mana"] == json!({"GENERIC":0,"W":0,"U":0,"B":1,"R":0,"G":0,"C":0})
        })
    {
        return Err(err("unsupported verse sacrifice instruction or source payment"));
    }
    let operation = Operation::InspectHandAndAct {
        target: HandInspectionTarget::TargetSlot { slot: 0 },
        visibility: HandVisibility::Look,
        chooser: HandChooser::Controller,
        action: HandInspectionAction::DiscardUpToVerse,
        predicate: Some(ObjectPredicate { zones: vec![Zone::Hand], ..Default::default() }),
        optional_owner_play_tax: None,
    };
    operation.validate().map_err(|error| err(error.to_string()))?;
    Ok(operation)
}

/// Closed lowerer for `"sacrifice"`.
///
/// Only source self-sacrifice (`card == "$source" | "$source.zone_object"`) is
/// representable on `Operation::SacrificeSource`. All other targets, player-chosen
/// sacrifices, and reveal followups fail closed.
pub fn lower_sacrifice(
    _ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    require_exact_keys(map, &["op", "card"], "sacrifice")?;
    let card = req_str(map, "card", "sacrifice")?;
    if is_source_binding(card) && targets.is_empty() {
        return Ok(Operation::SacrificeSource);
    }
    Err(err(format!(
        "`sacrifice` only supports source self-sacrifice (`Operation::SacrificeSource`); binding `{card}` has no native Operation variant"
    )))
}

/// Fail-closed lowerer for `"sacrifice_all"`.
///
/// No native mass-sacrifice `Operation` variant exists yet.
pub fn lower_sacrifice_all(
    _ctx: &LoweringContext<'_>,
    _map: &Map<String, Value>,
    _targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    Err(err(
        "`sacrifice_all` is blocked: no native mass-sacrifice Operation variant exists",
    ))
}

/// Fail-closed lowerer for `"edict"`.
///
/// No native opponent/player-chooses-permanent-to-sacrifice `Operation` variant exists yet.
pub fn lower_edict(
    _ctx: &LoweringContext<'_>,
    _map: &Map<String, Value>,
    _targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    Err(err(
        "`edict` is blocked: no native player-choice sacrifice Operation variant exists",
    ))
}
