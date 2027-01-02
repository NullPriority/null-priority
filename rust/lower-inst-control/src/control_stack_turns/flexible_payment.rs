use super::*;
use np_card_program::artifacts::{ManaColor, instruction::FlexibleManaPrice};

pub(super) fn lower(
    ctx: &LoweringContext<'_>, map: &Map<String, Value>, targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
    hooks: &crate::hooks::ControlHooks,
) -> LoweringResult<Operation> {
    let ability = require_ability(ctx)?;
    if !exact_payment_frame(ctx, map) || ability.active_zone != "battlefield"
        || !ctx.is_current_face(ability)
    {
        return Err(err("flexible mana price requires a sole authenticated battlefield trigger"));
    }
    let empty_cost = serde_json::json!({"B":0,"C":0,"G":0,"GENERIC":0,"R":0,"U":0,"W":0});
    let mana_life = serde_json::json!({"B":0,"C":0,"G":0,"GENERIC":1,"R":0,"U":0,"W":0});
    let draw = serde_json::json!({"op":"draw","player":"$controller","count":1,"private":true});
    let strike = serde_json::json!({"op":"grant_keyword_until_end_of_turn","card":"$target.0","keyword":"Double Strike"});
    let hybrid = |symbols: &[&str]| serde_json::json!({"amount":1,"predicate":null,
        "hybrid_symbols":symbols,"kind":"hybrid_mana","requirements":empty_cost,"schema_version":10});
    let wrapper = |payment: Value, result: &Value| serde_json::json!({"op":"offer_optional_mana_payment",
        "player":"$controller","schema_version":2,"payment":payment,"effects":[result]});
    let condition = ability.event_condition.as_ref();
    let hybrid_cap = ctx.has_capability("effect.choice.optional_hybrid_mana_payment");
    let (price, result) = match ability.event.as_str() {
        "permanent.sacrificed" if hybrid_cap && targets.is_empty()
            && condition == Some(&serde_json::json!({"all":[
                {"field":"previous_controller","op":"eq","value":"$source.controller"},
                {"field":"types","op":"contains_any","value":["creature"]}
            ]}))
            && wrapper(hybrid(&["U/B"]), &draw).as_object() == Some(map) => (
                FlexibleManaPrice::Hybrid { colors: [ManaColor::Blue, ManaColor::Black], count: 1 }, draw,
            ),
        "spell.cast" if hybrid_cap && targets.len() == 1
            && condition == Some(&serde_json::json!({"all":[
                {"field":"controller","op":"eq","value":"$source.controller"},
                {"not":{"field":"types","op":"contains_any","value":["creature"]}}
            ]}))
            && wrapper(hybrid(&["R/W","R/W"]), &strike).as_object() == Some(map) => (
                FlexibleManaPrice::Hybrid { colors: [ManaColor::White, ManaColor::Red], count: 2 }, strike,
            ),
        "creature.dies" if targets.is_empty() && ctx.has_capability("casting.additional_cost.fixed_life_payment")
            && condition == Some(&serde_json::json!({"any":[
                {"field":"card","op":"eq","value":"$source.ref"},
                {"all":[{"field":"subtypes","op":"contains_any","value":["elf"]},
                    {"field":"controller","op":"eq","value":"$source.controller"},
                    {"field":"card","op":"ne","value":"$source.ref"}]}
            ]}))
            && wrapper(serde_json::json!({"amount":1,"kind":"mana_life","predicate":null,
                "requirements":mana_life,"schema_version":21}), &draw).as_object() == Some(map) => (
                FlexibleManaPrice::ManaAndLife { mana: np_card_program::artifacts::ManaCost {
                    generic: 1, colored: [0; 6],
                }, life: 1 }, draw,
            ),
        _ => return Err(err("unsupported flexible resolution mana payment shape or event binding")),
    };
    let child = (hooks.lower_instruction)(
        &ctx.with_instruction_child(InstructionBranch::Then, 0), &result, targets, derivatives,
    )?;
    Ok(Operation::OfferFlexibleManaPayment { cost: price, then_body: vec![child] })
}
