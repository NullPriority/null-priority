//! Verify the sealed normal and Awaken source slots before constructing a paid program.

use np_lowering_input::context::{LoweringContext, LoweringError, LoweringResult};
use np_lowering_input::input::AbilityIR;
use np_card_program::artifacts::ManaCost;
use serde_json::{Value, json};

const CAPABILITY: &str = "casting.alternative_cost.awaken_fixed_mana";

pub struct AwakenPair<'a> {
    pub normal: &'a AbilityIR,
    pub mana: ManaCost,
    pub count: u32,
    pub paid: bool,
}

fn in_group(value: &Value) -> Value {
    match value {
        Value::String(value) if value == "$target.0" => json!("$target_group.clause_0.0"),
        Value::Array(items) => Value::Array(items.iter().map(in_group).collect()),
        Value::Object(fields) => Value::Object(fields.iter().map(|(name,value)|
            (name.clone(), in_group(value))).collect()),
        other => other.clone(),
    }
}

pub fn verify<'a>(
    ctx: &LoweringContext<'a>,
    ability: &'a AbilityIR,
) -> LoweringResult<Option<AwakenPair<'a>>> {
    let Some(raw) = ability.cost_schema.as_ref().and_then(|cost| cost.get("awaken"))
    else { return Ok(None) };
    let fail = || LoweringError::native("Awaken requires an exact printed price, source pair and land clause");
    let face = ctx.face.ok_or_else(fail)?;
    let proof = raw.as_object().ok_or_else(fail)?;
    let keys = ["awakened_fingerprint","count","instance_id","normal_fingerprint",
        "normal_mechanics","normal_targeted","requirements","schema_version"];
    if ctx.schema_version < 6 || ctx.record.layout != "normal" || !ctx.record.faces.is_empty()
        || ability.cost_schema.as_ref().and_then(Value::as_object).is_none_or(|schema| schema.len() != 1)
        || proof.len() != keys.len() || keys.iter().any(|key| !proof.contains_key(*key))
        || proof["schema_version"].as_u64() != Some(1)
        || !proof["normal_mechanics"].as_array().is_some_and(|items|
            !items.is_empty() && items.iter().all(|item| item.as_str().is_some_and(|value| !value.is_empty())))
    {
        return Err(fail());
    }
    let count = proof["count"].as_u64().and_then(|amount| u32::try_from(amount).ok())
        .filter(|amount| *amount > 0).ok_or_else(fail)?;
    let mana = np_lower_costs::costs::checked_mana_vector(&proof["requirements"], false, "Awaken")?;
    let mut printed = face.oracle_text.lines().enumerate().filter_map(|(index,line)|
        line.trim().strip_prefix("Awaken ").map(|text| (index,text)));
    let (index,text) = printed.next().ok_or_else(fail)?;
    let (n, cost) = text.split_once('—').ok_or_else(fail)?;
    let price = cost.trim().split_ascii_whitespace().next().ok_or_else(fail)?;
    let (printed_mana, remainder) = np_lower_costs::costs::parse_printed_mana_cost(Some(price))?;
    if printed.next().is_some() || printed_mana != mana || !remainder.is_empty()
        || n.trim() != count.to_string()
        || proof["instance_id"] != format!("{}:awaken:line:{}", face.face_id, index + 1)
    {
        return Err(fail());
    }
    let mut members = ctx.program.abilities.iter().filter(|member|
        member.event == "resolve" && member.active_zone == "stack"
            && member.resolved_face_id() == Some(face.face_id.as_str())
            && member.cost_schema.as_ref().and_then(|cost| cost.get("awaken")).is_some());
    let a = members.next().ok_or_else(fail)?;
    let b = members.next().ok_or_else(fail)?;
    if members.next().is_some() {
        return Err(fail());
    }
    let (normal, paid) = if a.has_coverage("awaken_body_normal") { (a,b) } else { (b,a) };
    if normal.key != ability.key && paid.key != ability.key
        || [normal,paid].into_iter().any(|member|
            member.cost_schema != ability.cost_schema || member.trust_level != "trusted"
                || member.requires_arbiter || !member.handlers.is_empty() || !member.modes.is_empty()
                || member.trigger_limit.is_some() || member.event_condition.is_some()
                || member.destination.as_deref() != Some("graveyard")
                || !member.has_capability(CAPABILITY)
                || !member.has_coverage("fixed_awaken_cast_variant"))
        || !normal.has_coverage("awaken_body_normal") || normal.has_coverage("awaken_body_paid")
        || !paid.has_coverage("awaken_body_paid") || paid.has_coverage("awaken_body_normal")
        || paid.ability_id != format!("{}:awaken", normal.ability_id)
        || !["target.revalidate_resolution","counter.producer.fixed_effect",
            "continuous.resolution.indefinite_target_land_animation","combat.attack.haste"]
            .iter().all(|cap| paid.has_capability(cap))
        || proof["normal_targeted"].as_bool() != Some(normal.target_schema.is_some())
    {
        return Err(fail());
    }
    let mut expected = normal.effects.clone();
    let (reference,schema) = if let Some(targets) = &normal.target_schema {
        let mut original = targets.as_object().ok_or_else(fail)?.clone();
        if original.remove("count").and_then(|count| count.as_u64()) != Some(1)
            || original.contains_key("groups")
        {
            return Err(fail());
        }
        original.insert("id".into(), json!("clause_0"));
        original.insert("min".into(), json!(1));
        original.insert("max".into(), json!(1));
        expected = expected.iter().map(in_group).collect();
        ("$target_group.clause_1.0",json!({"groups":[original,json!({
            "id":"clause_1","min":1,"max":1,"categories":["permanent"],
            "zones":["battlefield"],"controller_relation":"you","types_any":["land"]
        })]}))
    } else {
        ("$target.0",json!({"count":1,"categories":["permanent"],"zones":["battlefield"],
            "controller_relation":"you","types_any":["land"]}))
    };
    expected.push(json!({"op":"place_counters","card":reference,"counter":"+1/+1","amount":count,"source":"$source"}));
    expected.push(json!({"op":"apply_source_characteristics_until_end_of_turn","card":reference,"schema_version":21,
        "characteristics":{"settings":{"schema_version":2,"base_power":0,"base_toughness":0,
            "card_types":["Creature"],"colors":null,"creature_subtypes":["Elemental"],"keywords":["Haste"],
            "remove_all_abilities":false,"retain_creature_subtypes":true,"retain_types":true}}}));
    if paid.target_schema.as_ref() != Some(&schema) || paid.effects != expected
        || proof["normal_fingerprint"] != np_lower_cast_perms::cast_permissions::overload_body_fingerprint(
            &normal.effects, normal.target_schema.as_ref())?
        || proof["awakened_fingerprint"] != np_lower_cast_perms::cast_permissions::overload_body_fingerprint(
            &paid.effects, paid.target_schema.as_ref())?
    {
        return Err(fail());
    }
    Ok(Some(AwakenPair { normal, mana, count, paid: paid.key == ability.key }))
}

#[cfg(test)]
mod tests {
    use super::*;
    use np_lowering_input::input::{CardProgram, CardRecord, FaceIR};

    fn source_slots() -> (CardRecord, CardProgram) {
        let record = CardRecord {
            name:"Awaken fixture".into(), oracle_id:"awaken-fixture".into(), layout:"normal".into(),
            type_line:"Sorcery".into(), mana_cost:Some("{U}".into()), ..Default::default()
        };
        let face = FaceIR {
            face_id:"front".into(), type_line:"Sorcery".into(),
            oracle_text:"Draw two cards.\nAwaken 4—{5}{U}".into(),..Default::default()
        };
        let gain = json!({"op":"draw","player":"$controller","count":2,"private":true});
        let mut normal = AbilityIR {
            ability_id:"spell:front".into(), key:"fixture:spell:front".into(),
            face_id:Some("front".into()), event:"resolve".into(), active_zone:"stack".into(),
            destination:Some("graveyard".into()), trust_level:"trusted".into(),
            coverage:vec!["fixed_awaken_cast_variant".into(),"awaken_body_normal".into()],
            capability_dependencies:vec![CAPABILITY.into(),"zone.draw.library_to_hand".into()],
            effects:vec![gain.clone()],..Default::default()
        };
        let mut paid = normal.clone();
        paid.ability_id.push_str(":awaken");
        paid.key.push_str(":awaken");
        paid.coverage[1]="awaken_body_paid".into();
        paid.capability_dependencies.extend(["target.revalidate_resolution","counter.producer.fixed_effect",
            "continuous.resolution.indefinite_target_land_animation","combat.attack.haste"].map(str::to_owned));
        paid.target_schema = Some(json!({"count":1,"categories":["permanent"],"zones":["battlefield"],
            "controller_relation":"you","types_any":["land"]}));
        paid.effects = vec![gain,
            json!({"op":"place_counters","card":"$target.0","counter":"+1/+1","amount":4,"source":"$source"}),
            json!({"op":"apply_source_characteristics_until_end_of_turn","card":"$target.0","schema_version":21,
                "characteristics":{"settings":{"schema_version":2,"base_power":0,"base_toughness":0,
                    "card_types":["Creature"],"colors":null,"creature_subtypes":["Elemental"],"keywords":["Haste"],
                    "remove_all_abilities":false,"retain_creature_subtypes":true,"retain_types":true}}}),
        ];
        let fingerprint = |body: &AbilityIR|
            np_lower_cast_perms::cast_permissions::overload_body_fingerprint(&body.effects, body.target_schema.as_ref()).unwrap();
        let envelope = json!({"awaken":{"schema_version":1,"instance_id":"front:awaken:line:2","count":4,
            "normal_targeted":false,"normal_mechanics":["cr-121-drawing-a-card"],
            "requirements":{"GENERIC":5,"B":0,"C":0,"G":0,"R":0,"U":1,"W":0},
            "normal_fingerprint":fingerprint(&normal),"awakened_fingerprint":fingerprint(&paid)}});
        normal.cost_schema=Some(envelope.clone());
        paid.cost_schema=Some(envelope);
        let program=CardProgram {oracle_id:record.oracle_id.clone(),faces:vec![face],abilities:vec![normal,paid],..Default::default()};
        (record, program)
    }

    #[test]
    fn awaken_source_pair_checks_printed_count_price_and_the_exact_land_result() {
        let (record,mut program)=source_slots();
        let check=|program:&CardProgram| {
            let base=LoweringContext::new(&record,program,6);
            let ctx=base.with_face(&program.faces[0]);
            verify(&ctx,&program.abilities[1]).map(|pair|pair.is_some_and(|pair| pair.paid && pair.count==4))
        };
        assert!(check(&program).unwrap());
        let mut changed=program.clone();
        changed.faces[0].oracle_text="Draw two cards.\nAwaken 4—{4}{U}".into();
        assert!(check(&changed).is_err());
        let mut changed=program.clone();
        changed.faces[0].oracle_text="Draw two cards.\nAwaken 3—{5}{U}".into();
        assert!(check(&changed).is_err());
        program.abilities[1].target_schema.as_mut().unwrap()["controller_relation"]=json!("opponent");
        assert!(check(&program).is_err());
    }
}
