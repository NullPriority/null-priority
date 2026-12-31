//! Graveyard-to-battlefield reanimation lowering handlers.
//!
//! Extracted verbatim from `w7_inst_graveyard_mill.rs`.

use serde_json::{Map, Value};

use _np_rules_native::game::artifacts::action_targets::TargetRequirement;
use _np_rules_native::game::artifacts::instruction::{EntryCounterOperand, Operation};
use _np_rules_native::game::artifacts::{CardType, TokenDefinition};
use _np_rules_native::game::state::Zone;

use crate::lowering::context::{LoweringContext, LoweringResult, card_type_from_name, err, is_spell_source};
use crate::lowering::instructions::zone_moves::graveyard_return::{
    is_graveyard_target, require_bool, require_exact_keys, require_positive_u32, require_str,
    require_u16_eq,
};
use crate::lowering::quantities::lower_counter_kind;
use crate::lowering::instructions::zone_moves::reanimation_reanimate_ext::ReanimateExtSpec;

pub(crate) const CAP_REANIMATE_FIXED_TARGET: &str = "zone.reanimate.fixed_target";

pub(crate) const CAP_REANIMATE_FIXED_TARGET_SET: &str = "zone.reanimate.fixed_target_set";

const CAP_REANIMATE_CONDITIONAL_ENTRY_COUNTERS: &str = "zone.reanimate.conditional_entry_counters";

fn parse_card_type(raw: &str, op: &str) -> LoweringResult<CardType> {
    card_type_from_name(raw).ok_or_else(|| err(format!("`{op}` has unsupported card type `{raw}`")))
}


fn is_battlefield_admitted_source(ctx: &LoweringContext<'_>) -> bool {
    ctx.current_ability
        .is_some_and(|ab| ab.active_zone == "battlefield" && ab.event != "resolve")
}


fn is_non_spell_graveyard_target(target: &TargetRequirement) -> bool {
    match target {
        TargetRequirement::OwnGraveyard { .. } | TargetRequirement::AnyGraveyard { .. } => true,
        TargetRequirement::Object { predicate } => {
            predicate.zones == [Zone::Graveyard]
                && !predicate.types_all.contains(&CardType::Instant)
                && !predicate.types_all.contains(&CardType::Sorcery)
                && !predicate.types_any.contains(&CardType::Instant)
                && !predicate.types_any.contains(&CardType::Sorcery)
        }
        _ => false,
    }
}


fn parse_entry_counter(
    raw: &Value,
    schema_version: u16,
    op: &str,
) -> LoweringResult<EntryCounterOperand> {
    let ec = raw
        .as_object()
        .ok_or_else(|| err(format!("`{op}` field `entry_counter` must be an object")))?;
    require_exact_keys(ec, &["amount", "counter_name", "required_entry_type"], op)?;
    let kind = lower_counter_kind(require_str(ec, "counter_name", op)?, schema_version)?;
    let count = require_positive_u32(ec, "amount", op)?;
    let required_type = parse_card_type(require_str(ec, "required_entry_type", op)?, op)?;
    Ok(EntryCounterOperand {
        kind,
        count,
        required_type,
    })
}

// ---------------------------------------------------------------------------
// 1. unearth (dist=54, solo=34, ex: Royal Warden) — 62 corpus occurrences
// ---------------------------------------------------------------------------


pub(crate) fn lower_reanimate_w7(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if map.contains_key("followup") {
        let spec = crate::lowering::instructions::zone_moves::reanimation_reanimate_ext::parse_reanimate_followup(map, ctx.schema_version)?;
        return Err(err(format!(
            "`reanimate` with `followup` (sv={}, target={:?}, tapped={}) requires missing native runtime support for delayed departure, haste grant, power boost, top-of-graveyard selection, or entry override (`Operation::Reanimate` / `Operation::ReanimateTargets` only carry target slots, `tapped`, and optional typed `entry_counter`)",
            spec.inner_schema_version, spec.target, spec.tapped
        )));
    }
    if map.contains_key("death_enchantment_return_version") {
        let spec = crate::lowering::instructions::zone_moves::context_return_reanimate_ext::parse_death_enchantment_return(map, ctx.schema_version)?;
        return Err(err(format!(
            "`reanimate` with `death_enchantment_return_version={}` (sv={}, controller={:?}) requires missing return-as-enchantment flag on `Operation::Reanimate`",
            spec.version, spec.inner_schema_version, spec.controller
        )));
    }
    if map.contains_key("expected_zone_change_counter")
        || map.get("card").and_then(Value::as_str) == Some(crate::lowering::instructions::zone_moves::context_return_reanimate_ext::REF_CONTEXT_CARD)
    {
        let spec = crate::lowering::instructions::zone_moves::context_return_reanimate_ext::parse_context_card_lki(map, ctx.schema_version)?;
        return Err(err(format!(
            "`reanimate` with `expected_zone_change_counter` / `$context.card` (sv={}, controller={:?}, entry_counter={:?}, tapped={}, transformed_entry={}) requires missing LKI dies-return variant (`Operation::DeathReturnWithCounter` enforces Persist/Undying's zero-counter departure snapshot precondition and lacks `tapped` and `transformed_entry`)",
            spec.inner_schema_version,
            spec.controller,
            spec.entry_counter,
            spec.tapped,
            spec.transformed_entry
        )));
    }
    if map.contains_key("attachment_return") {
        let spec = crate::lowering::instructions::zone_moves::reattachment::parse_attachment_return(map, ctx.schema_version)?;
        return Err(err(format!(
            "`reanimate` with `attachment_return` (sv={}, nested_sv={}, scope={:?}, timing={:?}, transformed={}) requires missing attachment-departure graveyard return variant",
            spec.inner_schema_version,
            spec.nested_schema_version,
            spec.graveyard_scope,
            spec.timing,
            spec.transformed
        )));
    }
    if map.contains_key("attached_death_reattachment_version") {
        let spec = crate::lowering::instructions::zone_moves::reattachment::parse_attached_death_reattachment(map, ctx.schema_version)?;
        return Err(err(format!(
            "`reanimate` with `attached_death_reattachment_version={}` (stage_creature={}) requires missing attached-death reattachment variant",
            spec.version, spec.stage_creature
        )));
    }

    if ctx.schema_version < 4 || targets.len() != 1 {
        return Err(err(
            "reanimate requires a V4+ resolving spell and one target",
        ));
    }
    let spell = is_spell_source(ctx);
    let battlefield_v6 = ctx.schema_version >= 6 && is_battlefield_admitted_source(ctx);
    if !spell && !battlefield_v6 {
        return Err(err(
            "reanimate requires a V4+ resolving spell and one target",
        ));
    }
    if !is_graveyard_target(&targets[0]) {
        return Err(err("reanimate requires a single graveyard target"));
    }
    if matches!(&targets[0], TargetRequirement::Object { .. })
        && !is_non_spell_graveyard_target(&targets[0])
    {
        return Err(err(
            "reanimate with Object graveyard target requires a non-instant/non-sorcery predicate",
        ));
    }

    if let Some(ec_raw) = map.get("entry_counter") {
        if !spell {
            return Err(err(
                "reanimate requires a V4+ resolving spell and one target",
            ));
        }
        require_exact_keys(
            map,
            &[
                "op",
                "card",
                "controller",
                "entry_counter",
                "schema_version",
                "source",
                "tapped",
            ],
            "reanimate",
        )?;
        require_u16_eq(map, "schema_version", 6, "reanimate")?;
        if require_str(map, "card", "reanimate")? != "$target.0"
            || require_str(map, "controller", "reanimate")? != "$controller"
            || require_str(map, "source", "reanimate")? != "$stack"
            || require_bool(map, "tapped", "reanimate")?
            || !ctx.has_capability(CAP_REANIMATE_CONDITIONAL_ENTRY_COUNTERS)
        {
            return Err(err(
                "reanimation entry counter lacks its exact selected result",
            ));
        }
        let entry_counter = parse_entry_counter(ec_raw, ctx.schema_version, "reanimate")?;
        return Ok(Operation::Reanimate {
            target: 0,
            entry_counter: Some(entry_counter),
        });
    }

    require_exact_keys(map, &["op", "card", "controller", "tapped"], "reanimate")?;
    let tapped = require_bool(map, "tapped", "reanimate")?;
    if require_str(map, "card", "reanimate")? != "$target.0"
        || require_str(map, "controller", "reanimate")? != "$controller"
        || !ctx.has_capability(CAP_REANIMATE_FIXED_TARGET)
    {
        return Err(err("reanimate lacks its exact bound target or capability"));
    }

    if !tapped && spell && matches!(targets, [TargetRequirement::OwnGraveyard { .. }]) {
        return Ok(Operation::Reanimate {
            target: 0,
            entry_counter: None,
        });
    }
    if ctx.schema_version < 6 {
        return Err(err("reanimate lacks its exact bound target or capability"));
    }
    Ok(Operation::ReanimateTargets {
        targets: vec![0],
        tapped,
        entry_counter: None,
    })
}

// ---------------------------------------------------------------------------
// 3. recycle_graveyards_into_libraries (dist=17, solo=15, ex: Campfire)
// ---------------------------------------------------------------------------


pub(crate) fn lower_reanimate_targets_w7(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 6 {
        return Err(err("reanimate_targets requires a V6 resolving source"));
    }
    if !is_spell_source(ctx) && !is_battlefield_admitted_source(ctx) {
        return Err(err(
            "reanimate_targets requires a V6 resolving spell or admitted battlefield ability",
        ));
    }
    if map.contains_key("entry_counter") {
        require_exact_keys(
            map,
            &[
                "op",
                "cards",
                "maximum_targets",
                "schema_version",
                "battlefield_controller",
                "battlefield_tapped",
                "entry_counter",
            ],
            "reanimate_targets",
        )?;
    } else {
        require_exact_keys(
            map,
            &[
                "op",
                "cards",
                "maximum_targets",
                "schema_version",
                "battlefield_controller",
                "battlefield_tapped",
            ],
            "reanimate_targets",
        )?;
    }
    let max_targets = map
        .get("maximum_targets")
        .and_then(Value::as_u64)
        .and_then(|v| u16::try_from(v).ok())
        .ok_or_else(|| err("reanimate_targets maximum_targets must be u16"))?;
    let tapped = require_bool(map, "battlefield_tapped", "reanimate_targets")?;
    require_u16_eq(map, "schema_version", 1, "reanimate_targets")?;
    if require_str(map, "cards", "reanimate_targets")? != "$targets"
        || !(2..=6).contains(&max_targets)
        || !ctx.has_capability(CAP_REANIMATE_FIXED_TARGET_SET)
        || targets.is_empty()
        || targets.len() > usize::from(max_targets)
    {
        return Err(err(
            "reanimate_targets lacks its exact resolving source, targets, or capability",
        ));
    }
    if !targets.iter().all(is_graveyard_target) {
        return Err(err(
            "reanimate_targets requires every target to be a graveyard card target",
        ));
    }
    match require_str(map, "battlefield_controller", "reanimate_targets")? {
        "actor" => {}
        "owner" => {
            return Err(err(
                "reanimate_targets with `battlefield_controller: owner` requires a controller field on Operation::ReanimateTargets",
            ));
        }
        other => {
            return Err(err(format!(
                "reanimate_targets has invalid `battlefield_controller`: `{other}`"
            )));
        }
    }
    let entry_counter = match map.get("entry_counter") {
        None => None,
        Some(raw) => Some(parse_entry_counter(
            raw,
            ctx.schema_version,
            "reanimate_targets",
        )?),
    };
    let target_slots = (0..targets.len() as u8).collect();
    Ok(Operation::ReanimateTargets {
        targets: target_slots,
        tapped,
        entry_counter,
    })
}

// ---------------------------------------------------------------------------
// 9. grant_owned_graveyard_turn_play (dist=4, solo=4, ex: Kethis, the Hidden Hand)
// ---------------------------------------------------------------------------


pub(crate) fn lower_each_graveyard_return(
    _ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    require_exact_keys(
        map,
        &["each_graveyard_return_version", "op", "player"],
        "choose_option.each_graveyard_return_version",
    )?;
    if !targets.is_empty() {
        return Err(err(
            "`choose_option` (`each_graveyard_return_version`) must be untargeted",
        ));
    }
    require_u16_eq(
        map,
        "each_graveyard_return_version",
        2,
        "choose_option.each_graveyard_return_version",
    )?;
    if require_str(map, "player", "choose_option.each_graveyard_return_version")? != "$controller" {
        return Err(err(
            "`choose_option` (`each_graveyard_return_version`) requires `player: \"$controller\"`",
        ));
    }
    Err(err(
        "`choose_option` (`each_graveyard_return_version`) requires missing native artifact variant `Operation::ChooseAnyGraveyardCardToBattlefield`",
    ))
}

// ---------------------------------------------------------------------------
// 17. return_graveyard_card_to_owner_hand (W8F strict parser + V6 ReturnToHand)
// ---------------------------------------------------------------------------

/// Lowers strictly lossless schema-v6 `return_graveyard_card_to_owner_hand`
/// shapes onto `Operation::ReturnToHand { target: 0 }`, matching
/// `effects/admission.rs` (`OwnGraveyard`, `AnyGraveyard`, and
/// `Object { zones: [Graveyard] }` at v6+). Fails closed on LKI
/// (`$context.card` + `expected_zone_change_counter`), `$target_group.*`, and
/// subtype followups (`graveyard_return_subtype_draw`, `subtype_gy_return_power_life`).

pub(crate) fn lower_linked_aura_reanimate_w8(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    _targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    let spec = crate::lowering::instructions::zone_moves::reattachment::parse_linked_aura_reanimate_op(map, ctx.schema_version)?;
    match spec {
        ReanimateExtSpec::PrepareGraveyardCreatureAura(_) => Err(err(
            "`prepare_graveyard_creature_aura` requires missing native linked graveyard aura preparation variant",
        )),
        ReanimateExtSpec::ReanimateAttachedCreatureAura(aura_spec) => Err(err(format!(
            "`reanimate_attached_creature_aura` ({:?}) requires missing native linked graveyard aura return variant",
            aura_spec.kind
        ))),
        other => Err(err(format!(
            "unexpected linked aura reanimate spec: {other:?}"
        ))),
    }
}


#[cfg(test)]
mod tests {
    use super::*;
    use crate::lowering::input::{AbilityIR, CardProgram, CardRecord, FaceIR};
    use _np_rules_native::game::artifacts::ObjectPredicate;
    use serde_json::json;

    fn make_ctx(event: &str, zone: &str, caps: Vec<&str>) -> (CardRecord, CardProgram) {
        let ability = AbilityIR {
            key: format!("card-1:{event}:front:n1"),
            ability_id: format!("card-1:{event}:front:n1"),
            face_id: Some("front".to_string()),
            event: event.to_string(),
            active_zone: zone.to_string(),
            destination: (event == "resolve").then(|| "graveyard".to_string()),
            trust_level: "trusted".to_string(),
            capability_dependencies: caps.into_iter().map(str::to_string).collect(),
            coverage: vec!["generated_oracle_ir".to_string()],
            effects: vec![],
            provenance: json!({ "face_id": "front" }),
            ..Default::default()
        };
        let record = CardRecord {
            oracle_id: "card-1".to_string(),
            name: "Test Card".to_string(),
            layout: "normal".to_string(),
            type_line: if event == "resolve" {
                "Sorcery"
            } else {
                "Creature"
            }
            .to_string(),
            mana_cost: Some("{1}{B}".to_string()),
            commander_legal: true,
            ..Default::default()
        };
        let program = CardProgram {
            oracle_id: "card-1".to_string(),
            oracle_source_hash: "0".repeat(64),
            rulings_source_hash: "0".repeat(64),
            fingerprint: "0".repeat(64),
            trust_level: "trusted".to_string(),
            faces: vec![FaceIR {
                face_id: "front".to_string(),
                type_line: record.type_line.clone(),
                ..Default::default()
            }],
            abilities: vec![ability],
            ..Default::default()
        };
        (record, program)
    }

    fn as_map(v: &Value) -> &Map<String, Value> {
        v.as_object().expect("test JSON must be an object")
    }

    fn own_gy_creature() -> TargetRequirement {
        TargetRequirement::OwnGraveyard {
            predicate: ObjectPredicate {
                zones: vec![Zone::Graveyard],
                types_all: vec![CardType::Creature],
                ..ObjectPredicate::default()
            },
            maximum_mana_value: None,
        }
    }

    fn any_gy_creature() -> TargetRequirement {
        TargetRequirement::AnyGraveyard {
            predicate: ObjectPredicate {
                zones: vec![Zone::Graveyard],
                types_all: vec![CardType::Creature],
                ..ObjectPredicate::default()
            },
            maximum_mana_value: None,
        }
    }

    #[test]
    fn reanimate_accepts_spell_and_v6_battlefield_rejects_dies_return_context() {
        let (rec, prog) = make_ctx("resolve", "stack", vec![CAP_REANIMATE_FIXED_TARGET]);
        let ctx = LoweringContext::new(&rec, &prog, 6)
            .for_ability(&prog.abilities[0])
            .unwrap();
        let mut derivs = Vec::new();
        let ok = json!({
            "op": "reanimate",
            "card": "$target.0",
            "controller": "$controller",
            "tapped": false
        });
        assert_eq!(
            lower_reanimate_w7(&ctx, as_map(&ok), &[own_gy_creature()], &mut derivs).unwrap(),
            Operation::Reanimate {
                target: 0,
                entry_counter: None,
            }
        );

        let (bf_rec, bf_prog) = make_ctx(
            "permanent.enter.self",
            "battlefield",
            vec![CAP_REANIMATE_FIXED_TARGET],
        );
        let bf_ctx = LoweringContext::new(&bf_rec, &bf_prog, 6)
            .for_ability(&bf_prog.abilities[0])
            .unwrap();
        assert_eq!(
            lower_reanimate_w7(&bf_ctx, as_map(&ok), &[any_gy_creature()], &mut derivs).unwrap(),
            Operation::ReanimateTargets {
                targets: vec![0],
                tapped: false,
                entry_counter: None,
            }
        );

        let dies_return = json!({
            "op": "reanimate",
            "card": "$context.card",
            "controller": "$context.owner",
            "entry_counter": null,
            "expected_zone_change_counter": "$context.card_zone_change_counter",
            "schema_version": 2,
            "source": "$stack",
            "tapped": false
        });
        let err = lower_reanimate_w7(&bf_ctx, as_map(&dies_return), &[], &mut derivs).unwrap_err();
        assert!(err.message.contains("expected_zone_change_counter"));
    }

    #[test]
    fn reanimate_targets_accepts_v6_battlefield_and_rejects_owner_controller() {
        let (rec, prog) = make_ctx(
            "permanent.leave.self",
            "battlefield",
            vec![CAP_REANIMATE_FIXED_TARGET_SET],
        );
        let ctx = LoweringContext::new(&rec, &prog, 6)
            .for_ability(&prog.abilities[0])
            .unwrap();
        let mut derivs = Vec::new();
        let ok = json!({
            "op": "reanimate_targets",
            "cards": "$targets",
            "maximum_targets": 2,
            "schema_version": 1,
            "battlefield_controller": "actor",
            "battlefield_tapped": false
        });
        assert_eq!(
            lower_reanimate_targets_w7(
                &ctx,
                as_map(&ok),
                &[own_gy_creature(), own_gy_creature()],
                &mut derivs
            )
            .unwrap(),
            Operation::ReanimateTargets {
                targets: vec![0, 1],
                tapped: false,
                entry_counter: None,
            }
        );

        let bad_owner = json!({
            "op": "reanimate_targets",
            "cards": "$targets",
            "maximum_targets": 2,
            "schema_version": 1,
            "battlefield_controller": "owner",
            "battlefield_tapped": false
        });
        let err =
            lower_reanimate_targets_w7(&ctx, as_map(&bad_owner), &[own_gy_creature()], &mut derivs)
                .unwrap_err();
        assert!(err.message.contains("battlefield_controller: owner"));

        let v5_ctx = LoweringContext::new(&rec, &prog, 5)
            .for_ability(&prog.abilities[0])
            .unwrap();
        assert!(
            lower_reanimate_targets_w7(&v5_ctx, as_map(&ok), &[own_gy_creature()], &mut derivs)
                .is_err()
        );
    }
}
