//! Impulsive-exile cast-until-filter validators split verbatim from `w7_inst_exile_phase.rs`.

use serde_json::{Map, Value};

use _np_rules_native::game::artifacts::TokenDefinition;
use _np_rules_native::game::artifacts::action_targets::TargetRequirement;
use _np_rules_native::game::artifacts::instruction::Operation;

use crate::lowering::context::{
    LoweringContext, LoweringResult, err, require_exact_fields_labeled as require_exact_keys,
    require_v6, str_field,
};


fn u64_field(map: &Map<String, Value>, key: &str) -> Option<u64> {
    map.get(key).and_then(Value::as_u64)
}


/// These versions differ in both the optional cast and the disposition of
/// uncast cards. Never treat an unbounded scan as Discover.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
enum NonlandScan {
    LeaveExiled,
    CappedToHand(u32),
    SourcePowerBottomRandom,
}

fn parse_nonland_scan(map: &Map<String, Value>) -> LoweringResult<NonlandScan> {
    let label = "exile_until_nonland_then_cast";
    if str_field(map, "op") != Some(label) || str_field(map, "player") != Some("$controller") {
        return Err(err("nonland scan requires the controller's library"));
    }
    match u64_field(map, "schema_version") {
        Some(version @ (1 | 4)) => {
            require_exact_keys(map, &["op", "player", "schema_version"], label)?;
            Ok(if version == 1 {
                NonlandScan::LeaveExiled
            } else {
                NonlandScan::SourcePowerBottomRandom
            })
        }
        Some(2) => {
            require_exact_keys(map, &["op", "player", "schema_version", "nonland_cast_limit"], label)?;
            let limit = u64_field(map, "nonland_cast_limit")
                .and_then(|n| u32::try_from(n).ok())
                .ok_or_else(|| err("nonland scan requires an unsigned mana value limit"))?;
            Ok(NonlandScan::CappedToHand(limit))
        }
        _ => Err(err("unsupported nonland scan schema")),
    }
}

fn fail_missing(op: &str, variant: &str) -> LoweringResult<Operation> {
    Err(err(format!("{op} missing artifact variant: {variant}")))
}


/// Verified fail-closed validator for `exile_until_nonland_then_cast` (7 corpus occ).
pub(crate) fn lower_exile_until_nonland_then_cast(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    require_v6(ctx, "exile_until_nonland_then_cast")?;
    if !targets.is_empty() {
        return Err(err("exile_until_nonland_then_cast does not accept targets"));
    }
    let missing = match parse_nonland_scan(map)? {
        NonlandScan::LeaveExiled => "first nonland free cast with uncast cards remaining in exile",
        NonlandScan::CappedToHand(_) => "first nonland capped free cast with uncast candidate to hand",
        NonlandScan::SourcePowerBottomRandom => "first nonland source-power cast with random bottom cleanup",
    };
    fail_missing("exile_until_nonland_then_cast", missing)
}


#[derive(Clone,Copy,Debug,Eq,PartialEq)]
enum ScanSupplier { DamagedPlayer, TargetOpponent }

fn instant_scan_supplier(
    map: &Map<String,Value>, targets: &[TargetRequirement], event: &str, condition: Option<&Value>,
) -> LoweringResult<ScanSupplier> {
    require_exact_keys(map,&["op","player","supplier","schema_version"],"exile_until_instant_or_sorcery")?;
    if str_field(map,"op")!=Some("exile_until_instant_or_sorcery")
        || str_field(map,"player")!=Some("$controller") || u64_field(map,"schema_version")!=Some(1)
    {
        return Err(err("invalid supplier scan envelope"));
    }
    match (str_field(map,"supplier"),event,targets) {
        (Some("$target.0"),"activate",[TargetRequirement::OpponentPlayer]) if condition.is_none() =>
            Ok(ScanSupplier::TargetOpponent),
        (Some("$context.target"),"damage.dealt.self",[]) if condition==Some(&serde_json::json!({"all":[
            {"field":"target_kind","op":"eq","value":"player"},
            {"field":"combat","op":"truthy","value":true},
            {"field":"source_logical_object_id","op":"eq","value":"$source.logical_object_id"}
        ]})) => Ok(ScanSupplier::DamagedPlayer),
        _ => Err(err("supplier scan requires a damaged player or a single opponent target")),
    }
}

pub(crate) fn lower_exile_until_instant_or_sorcery(
    ctx:&LoweringContext<'_>, map:&Map<String,Value>, targets:&[TargetRequirement],
    _derivatives:&mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    require_v6(ctx,"exile_until_instant_or_sorcery")?;
    let ab=ctx.current_ability.ok_or_else(||err("missing supplier scan source"))?;
    if ab.active_zone!="battlefield" || !ab.has_capability("library.exile_until_instant_or_sorcery.cast_and_return")
        || ab.effects.len()!=1 || ab.effects[0].as_object()!=Some(map)
    {
        return Err(err("unsupported supplier scan source"));
    }
    let supplier=instant_scan_supplier(map,targets,&ab.event,ab.event_condition.as_ref())?;
    // Discover currently grants a turn-long permission. It cannot authorize an
    // immediate cast with a different library owner or clean up declined hits.
    Err(err(format!("instant or sorcery scan from {supplier:?} needs a resolving free cast and random supplier cleanup")))
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    #[test]
    fn supplier_scan_rejects_unbound_players_and_crossed_sources() {
        let mut v=serde_json::json!({"op":"exile_until_instant_or_sorcery","player":"$controller",
            "supplier":"$target.0","schema_version":1});
        let opp=[TargetRequirement::OpponentPlayer];
        assert_eq!(instant_scan_supplier(v.as_object().unwrap(),&opp,"activate",None).unwrap(),ScanSupplier::TargetOpponent);
        assert!(instant_scan_supplier(v.as_object().unwrap(),&[TargetRequirement::Player],"activate",None).is_err());
        v["supplier"]=serde_json::json!("$context.target");
        let condition=serde_json::json!({"all":[{"field":"target_kind","op":"eq","value":"player"},
            {"field":"combat","op":"truthy","value":true},
            {"field":"source_logical_object_id","op":"eq","value":"$source.logical_object_id"}]});
        assert_eq!(instant_scan_supplier(v.as_object().unwrap(),&[],"damage.dealt.self",Some(&condition)).unwrap(),
            ScanSupplier::DamagedPlayer);
        assert!(instant_scan_supplier(v.as_object().unwrap(),&[],"damage.dealt.self",None).is_err());
        assert!(instant_scan_supplier(v.as_object().unwrap(),&opp,"activate",None).is_err());
    }

    #[test]
    fn nonland_scan_versions_preserve_decline_and_cleanup_rules() {
        let mut map = json!({
            "op": "exile_until_nonland_then_cast",
            "player": "$controller",
            "schema_version": 1,
        }).as_object().unwrap().clone();
        assert_eq!(parse_nonland_scan(&map).unwrap(), NonlandScan::LeaveExiled);
        map.insert("nonland_cast_limit".into(), json!(8));
        assert!(parse_nonland_scan(&map).is_err());
        map.insert("schema_version".into(), json!(2));
        assert_eq!(parse_nonland_scan(&map).unwrap(), NonlandScan::CappedToHand(8));
        for invalid in [json!(true), json!(-1), json!(null), json!(4294967296u64)] {
            map.insert("nonland_cast_limit".into(), invalid);
            assert!(parse_nonland_scan(&map).is_err());
        }
        map.remove("nonland_cast_limit");
        assert!(parse_nonland_scan(&map).is_err());
        map.insert("schema_version".into(), json!(4));
        assert_eq!(parse_nonland_scan(&map).unwrap(), NonlandScan::SourcePowerBottomRandom);
        map.insert("player".into(), json!("opponent"));
        assert!(parse_nonland_scan(&map).is_err());
        map.insert("player".into(), json!("$controller"));
        map.insert("schema_version".into(), json!(3));
        assert!(parse_nonland_scan(&map).is_err());
    }
}
