//! Closed lowering helpers for `destroy` and `destroy_all`, plus shared
//! Wave 9 zone-move helpers (split from `w9_bounce_exile_destroy.rs`).

use serde_json::{Map, Value};

use _np_rules_native::game::artifacts::action_targets::TargetRequirement;
use _np_rules_native::game::artifacts::instruction::{
    DestroyAllFollowup, Operation, RecipientRef,
};
use _np_rules_native::game::artifacts::object_predicate::{ControllerRelation, ObjectPredicate};
use _np_rules_native::game::artifacts::recipient::{DestructionBatch, RegenerationPolicy};
use _np_rules_native::game::artifacts::TokenDefinition;
use _np_rules_native::game::state::Zone;

use crate::lowering::context::{
    LoweringContext, LoweringResult, err, is_spell_source,
    require_allowed_keys_in_op as require_allowed_keys,
    require_exact_keys_for_op as require_exact_keys, str_field,
};
use crate::lowering::predicates::{lower_mana_value_filter, lower_object_predicate};
use crate::lowering::targets::is_permanent_target_list;
// [refactor] split from w8_inst_destroy_regen

pub(crate) const CAP_COUNTER_ABSENCE: &str = "state_query.permanent.counter_absence";
const CAP_MANA_VALUE_FILTER: &str = "state_query.permanent.mana_value_filter";
const CAP_DESTROY_FIXED_SET: &str = "permanent.destroy.fixed_set";
const CAP_ACTIVATED_SACRIFICE_SOURCE: &str = "activation.source_zone_change.fixed";

pub(crate) fn req_str<'a>(map: &'a Map<String, Value>, key: &str, op: &str) -> LoweringResult<&'a str> {
    str_field(map, key).ok_or_else(|| err(format!("`{op}` requires string field `{key}`")))
}

fn req_bool(map: &Map<String, Value>, key: &str, op: &str) -> LoweringResult<bool> {
    map.get(key)
        .and_then(Value::as_bool)
        .ok_or_else(|| err(format!("`{op}` requires boolean field `{key}`")))
}

pub(crate) fn is_event_zone(ctx: &LoweringContext<'_>, event: &str, zone: &str) -> bool {
    ctx.current_ability
        .is_some_and(|a| a.event == event && a.active_zone == zone)
}

fn is_battlefield_trigger_event(ctx: &LoweringContext<'_>) -> bool {
    matches!(
        ctx.current_ability
            .map(|a| (a.event.as_str(), a.active_zone.as_str())),
        Some((
            "permanent.enter.self" | "step.begin" | "damage.dealt" | "damage.dealt.self",
            "battlefield"
        ))
    )
}

fn has_sacrifice_source_cost(ctx: &LoweringContext<'_>) -> bool {
    ctx.current_ability
        .and_then(|a| a.cost_schema.as_ref())
        .and_then(Value::as_object)
        .and_then(|c| c.get("sacrifice_source"))
        .and_then(Value::as_bool)
        == Some(true)
}

fn parse_regeneration(map: &Map<String, Value>, op: &str) -> LoweringResult<RegenerationPolicy> {
    match map.get("regeneration_prohibited") {
        None => Ok(RegenerationPolicy::Allowed),
        Some(v) if v.as_bool() == Some(true) => Ok(RegenerationPolicy::Prohibited),
        Some(_) => Err(err(format!(
            "`{op}` requires `regeneration_prohibited` to be `true` when present"
        ))),
    }
}

fn parse_controller_relation(raw: &str, op: &str) -> LoweringResult<ControllerRelation> {
    match raw {
        "any" => Ok(ControllerRelation::Any),
        "actor" | "controller" | "self" => Ok(ControllerRelation::ContextController),
        "opponent" | "opponents" => Ok(ControllerRelation::Opponent),
        other => Err(err(format!(
            "`{op}` does not support controller_relation `{other}`"
        ))),
    }
}

fn parse_target_slot(raw: &str) -> Option<u8> {
    let rest = raw.strip_prefix("$target.")?;
    if rest.is_empty() || (rest.len() > 1 && rest.starts_with('0')) {
        return None;
    }
    if !rest.bytes().all(|b| b.is_ascii_digit()) {
        return None;
    }
    rest.parse::<u8>().ok()
}

pub(crate) fn require_target_slot<'a>(
    raw: &str,
    targets: &'a [TargetRequirement],
    op: &str,
) -> LoweringResult<(u8, &'a TargetRequirement)> {
    let slot = parse_target_slot(raw).ok_or_else(|| {
        err(format!(
            "`{op}` does not support target binding `{raw}` (expected `$target.<slot>`)"
        ))
    })?;
    let target = targets.get(usize::from(slot)).ok_or_else(|| {
        err(format!(
            "`{op}` target slot {slot} is out of bounds for {} target requirement(s)",
            targets.len()
        ))
    })?;
    Ok((slot, target))
}

pub(crate) fn is_graveyard_target(target: &TargetRequirement) -> bool {
    matches!(
        target,
        TargetRequirement::OwnGraveyard { .. } | TargetRequirement::AnyGraveyard { .. }
    ) || matches!(
        target,
        TargetRequirement::Object { predicate }
            if predicate.zones.as_slice() == [Zone::Graveyard]
    )
}

pub(crate) fn is_battlefield_object_target(target: &TargetRequirement) -> bool {
    match target {
        TargetRequirement::Creature
        | TargetRequirement::Planeswalker
        | TargetRequirement::Battle
        | TargetRequirement::CreatureOrPlaneswalker
        | TargetRequirement::MentorAttackingCreature => true,
        TargetRequirement::Object { predicate } => {
            predicate.zones.as_slice() == [Zone::Battlefield]
        }
        TargetRequirement::ObjectAlternatives { predicates } => {
            !predicates.is_empty()
                && predicates
                    .iter()
                    .all(|p| p.zones.as_slice() == [Zone::Battlefield])
        }
        _ => false,
    }
}

pub(crate) fn is_source_binding(raw: &str) -> bool {
    matches!(raw, "$source" | "$source.zone_object")
}

pub(crate) fn parse_target_slots_binding(targets: &[TargetRequirement], op: &str) -> LoweringResult<Vec<u8>> {
    if targets.is_empty() {
        return Err(err(format!(
            "`{op}` with `cards: \"$targets\"` requires at least one target requirement"
        )));
    }
    if targets.len() > usize::from(u8::MAX) {
        return Err(err(format!("`{op}` target slot count exceeds u8::MAX")));
    }
    for (idx, target) in targets.iter().enumerate() {
        if !is_battlefield_object_target(target) && !is_graveyard_target(target) {
            return Err(err(format!(
                "`{op}` target slot {idx} must be a battlefield or graveyard object target"
            )));
        }
    }
    Ok((0..targets.len() as u8).collect())
}

fn fail_closed_destroy_w8(
    schema_version: u16,
    map: &Map<String, Value>,
) -> LoweringResult<Operation> {
    let spec = crate::lowering::instructions::zone_moves::destruction_destroy_regen::parse_destroy_spec(map, schema_version)?;
    match crate::lowering::instructions::zone_moves::destruction_destroy_regen::lower_admitted_destroy(&spec) {
        Err(e) => Err(e),
        Ok(op @ Operation::DestroyEventObject { .. }) => Ok(op),
        Ok(_) => Err(err(
            "`destroy` Wave 8 spec validated under schema_version >= 6 but cannot lower: extended Wave 8 destroy spec has no matching native Operation variant",
        )),
    }
}

/// Closed lowerer for `"destroy"`.
///
/// - `schema_version < 3`: requires creature target `$target.<slot>` -> `Operation::Destroy { target: slot }`.
/// - `schema_version >= 3`: permanent target `$target.<slot>` (including multi-target
///   shapes like `$target.1` from `target_player_sequences`) with optional
///   `regeneration_prohibited: true` -> `Operation::DestructionBatch`.

fn lower_entry_destroy_or_exile(
    ctx: &LoweringContext<'_>, map: &Map<String, Value>, targets: &[TargetRequirement],
) -> LoweringResult<Operation> {
    use _np_rules_native::game::artifacts::instruction_path::EffectCondition;
    use _np_rules_native::game::artifacts::quantity::PublicCondition;
    use _np_rules_native::game::artifacts::CombatStateFilter;
    let creature = |predicate: &ObjectPredicate| {
        let mut expected = ObjectPredicate {
            zones: vec![Zone::Battlefield], combat_state: Some(CombatStateFilter::Attacking),
            ..Default::default()
        };
        expected.types_all = vec![_np_rules_native::game::artifacts::CardType::Creature];
        if predicate == &expected { return true; }
        expected.types_all.clear();
        expected.types_any = vec![_np_rules_native::game::artifacts::CardType::Creature];
        predicate == &expected
    };
    let expected = serde_json::json!({"op":"destroy","card":"$target.0",
        "followup":{"kind":"destroy_subtype_exile","schema_version":1,"subtype":"demon"}});
    if ctx.schema_version < 6 || ctx.current_mode.is_some() || ctx.has_instruction_children()
        || expected.as_object() != Some(map)
        || !matches!(targets, [TargetRequirement::Object { predicate }] if creature(predicate))
        || !ctx.current_ability.is_some_and(|ability| ability.event == "permanent.enter.self"
            && ability.active_zone == "battlefield" && ability.effects.as_slice() == [expected]
            && ["permanent.destroy.conditional_subtype_exile","permanent.destroy.effect",
                "permanent.exile.effect","target.revalidate_resolution"].iter().all(|cap| ability.has_capability(cap)))
    {
        return Err(err("entry removal requires the exact attacking creature and Demon replacement"));
    }
    Ok(Operation::Conditional {
        condition: EffectCondition::PublicCondition(PublicCondition::TargetMatches { slot: 0,
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield], subtypes_all: vec!["demon".into()],
                ..Default::default()
            },
        }),
        then_body: vec![Operation::Exile { target: 0 }],
        else_body: vec![Operation::Destroy { target: 0 }],
    })
}

/// - Fails closed on non-permanent targets, `$source` self-destroy, unknown fields,
///   and `regeneration_prohibited: false`.
pub(crate) fn lower_destroy(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if map.get("followup").and_then(|hint| hint.get("kind")).and_then(Value::as_str)
        == Some("destroy_subtype_exile") {
        return lower_entry_destroy_or_exile(ctx, map, targets);
    }

    if ctx.schema_version < 3 {
        require_exact_keys(map, &["op", "card"], "destroy")?;
        let card = req_str(map, "card", "destroy")?;
        let (slot, target) = require_target_slot(card, targets, "destroy")?;
        if *target == TargetRequirement::Creature {
            return Ok(Operation::Destroy { target: slot });
        }
        return Err(err(
            "`destroy` with schema_version < 3 requires a creature target slot",
        ));
    }

    if ctx.schema_version >= 6 && crate::lowering::attachments::source_source_attachment::is_source_attachment_card(map) {
        return crate::lowering::attachments::source_source_attachment::lower_source_attachment_card_gap_w8(
            ctx,
            map,
            targets,
            derivatives,
        );
    }

    if ctx.schema_version >= 6
        && str_field(map, "card") == Some("$event.permanent_object")
        && is_event_zone(ctx, "damage.received", "battlefield")
    {
        require_allowed_keys(map, &["op", "card", "regeneration_prohibited"], "destroy")?;
        if str_field(map, "op") != Some("destroy")
            || !targets.is_empty() || !ctx.has_capability("resolution.event_object.fixed_result")
        {
            return Err(err("damage-received destruction requires the untargeted damage recipient"));
        }
        let regeneration = parse_regeneration(map, "destroy")?;
        if regeneration == RegenerationPolicy::Prohibited
            && !ctx.has_capability("permanent.destroy.regeneration_prohibition")
        {
            return Err(err("damage-received destruction lacks its declared regeneration prohibition"));
        }
        return Ok(Operation::DestroyEventObject {
            ref_kind: _np_rules_native::game::artifacts::instruction::EventObjectRef::DamagedPermanent,
            regeneration,
        });
    }

    if ctx.schema_version >= 6
        && is_event_zone(ctx, "resolve", "stack")
        && ctx.has_capability("permanent.destroy.target_artifact_treasure_result")
    {
        use _np_rules_native::game::artifacts::instruction::DestroyAllFollowup;
        use _np_rules_native::game::artifacts::object_predicate::ObjectPredicate;
        use _np_rules_native::game::artifacts::CardType;
        require_exact_keys(map, &["op","card","followup"], "artifact destruction followup")?;
        let expected = ObjectPredicate { zones: vec![Zone::Battlefield],
            types_any: vec![CardType::Land, CardType::Artifact], ..ObjectPredicate::default() };
        if str_field(map, "op") != Some("destroy") || str_field(map, "card") != Some("$target.0")
            || !matches!(targets, [TargetRequirement::Object { predicate }]
                if matches!(predicate.types_any.as_slice(), [CardType::Land, CardType::Artifact] | [CardType::Artifact, CardType::Land])
                    && predicate == &ObjectPredicate { types_any:predicate.types_any.clone(), ..expected })
            || !ctx.has_capability("permanent.destroy.effect")
            || !ctx.has_capability("token.creation.fixed_definition")
            || !ctx.has_capability("target.revalidate_resolution")
        {
            return Err(err("artifact destruction followup needs its one artifact-or-land target"));
        }
        let Some(followup) = map.get("followup").and_then(Value::as_object) else {
            return Err(err("artifact destruction followup must be an object"));
        };
        require_exact_keys(followup, &["schema_version","token"], "artifact destruction followup")?;
        let token = &followup["token"];
        if followup["schema_version"].as_u64() != Some(1)
            || token.get("controller").and_then(Value::as_str) != Some("$controller")
            || token.get("op").and_then(Value::as_str) != Some("create_token")
            || token.get("quantity").and_then(Value::as_u64) != Some(1)
            || token.pointer("/characteristics/type_line").and_then(Value::as_str) != Some("Token Artifact — Treasure")
            || token.pointer("/characteristics/activated_ability_profile").and_then(Value::as_str)
                != Some("tap_sac_any_color_mana_v1")
        {
            return Err(err("artifact destruction followup needs one fixed Treasure"));
        }
        let token = crate::lowering::tokens::lower_fixed_token(ctx, token)?;
        let token = crate::lowering::tokens::register_token(derivatives, token);
        return Ok(Operation::DestroyAllWithFollowup {
            batch: DestructionBatch {
                recipients: RecipientRef::AnnouncedTarget { slot: 0 },
                regeneration: RegenerationPolicy::Allowed,
            },
            scope: ObjectPredicate { zones: vec![Zone::Battlefield],
                types_all: vec![CardType::Artifact], ..ObjectPredicate::default() },
            followup: DestroyAllFollowup::CreateTokenPerDestroyed { token, tapped: false },
        });
    }

    if ctx.schema_version >= 6 && (map.contains_key("revolt_mana_value_destruction_version")
        || map.contains_key("conditional_destroy_target_state"))
    {
        use _np_rules_native::game::artifacts::instruction::CreatureDestructionCondition;
        if !crate::lowering::targets::is_creature_target_list(targets)
            || str_field(map, "op") != Some("destroy")
            || str_field(map, "card") != Some("$target.0")
            || !ctx.has_capability("permanent.destroy.effect")
            || !ctx.has_capability("target.revalidate_resolution")
        {
            return Err(err("conditional destruction needs its single creature target"));
        }
        let condition = if map.contains_key("revolt_mana_value_destruction_version") {
            require_exact_keys(map, &["op", "card", "revolt_mana_value_destruction_version"], "destroy")?;
            if map["revolt_mana_value_destruction_version"].as_u64() != Some(1)
                || !is_event_zone(ctx, "resolve", "stack")
                || !ctx.has_capability("condition.history.fixed_public_query")
                || !ctx.has_capability("permanent.destroy.revolt_mana_value")
            {
                return Err(err("revolt needs its resolving spell and committed departure query"));
            }
            CreatureDestructionCondition::ManaValueWithBattlefieldDeparture { maximum: 2, raised_maximum: 4 }
        } else {
            let expected = serde_json::json!({"op":"destroy","card":"$target.0",
                "conditional_destroy_target_state":1,"target_condition":{"has_any_counter":false,
                    "queries_any":[{"colors_all":[],"colors_any":[],"controller":null,"exclude_ref":null,
                        "excluded_types":[],"include_phased_out":false,"keywords_all":[],"known_to_actor":null,
                        "owner":null,"subtypes_all":[],"supertypes_all":[],"tapped":true,
                        "token":null,"types_all":["creature"],"types_any":[],"zones":["battlefield"]}]}});
            if expected.as_object() != Some(map)
                || !is_event_zone(ctx, "spell.cast", "battlefield")
                || !ctx.has_capability("continuous.resolution.temporary_target_interactions")
                || !ctx.has_capability("effect.choice.optional_fixed")
            {
                return Err(err("conditional destruction needs its resolving tapped-creature check"));
            }
            CreatureDestructionCondition::Tapped
        };
        return Ok(Operation::DestroyCreatureIf { target: 0, condition });
    }

    if ctx.schema_version >= 6
        && (map.contains_key("followup")
            || map.contains_key("revolt_mana_value_destruction_version")
            || map.contains_key("conditional_destroy_target_state")
            || map.contains_key("target_condition")
            || map.get("card").is_some_and(Value::is_object)
            || map.get("card").and_then(Value::as_str).is_some_and(|raw| {
                raw == "$source.zone_object"
                    || raw.starts_with("$event.")
                    || raw.starts_with("$target_group.")
            }))
    {
        return fail_closed_destroy_w8(ctx.schema_version, map);
    }

    require_allowed_keys(map, &["op", "card", "regeneration_prohibited"], "destroy")?;
    let regeneration = parse_regeneration(map, "destroy")?;
    let card = req_str(map, "card", "destroy")?;
    let (slot, target) = require_target_slot(card, targets, "destroy")?;
    let valid_target = if slot == 0 && targets.len() == 1 {
        is_permanent_target_list(targets) || is_battlefield_object_target(target)
    } else {
        is_battlefield_object_target(target)
    };
    if !valid_target {
        return Err(err(
            "`destroy` requires `card: \"$target.<slot>\"` targeting a battlefield permanent",
        ));
    }

    let selected_source_sacrifice = ctx.schema_version >= 5
        && is_event_zone(ctx, "activate", "battlefield")
        && has_sacrifice_source_cost(ctx)
        && ctx.has_capability(CAP_ACTIVATED_SACRIFICE_SOURCE);
    if !selected_source_sacrifice && !is_spell_source(ctx) && ctx.current_ability.is_none() {
        return Err(err("`destroy` requires an active ability context"));
    }

    Ok(Operation::DestructionBatch {
        batch: DestructionBatch {
            recipients: RecipientRef::AnnouncedTarget { slot },
            regeneration,
        },
    })
}

fn lower_destroy_all_batch(
    ctx: &LoweringContext<'_>,
    selector: &Map<String, Value>,
    source_incarnation_exclusion: bool,
    regeneration: RegenerationPolicy,
) -> LoweringResult<DestructionBatch> {
    let has_mv = selector.contains_key("mana_value_filter");
    let has_counter_absence = selector
        .get("query")
        .and_then(Value::as_object)
        .and_then(|q| q.get("state_predicate"))
        .and_then(Value::as_object)
        .is_some_and(|sp| sp.contains_key("counter_absence"));

    let expected_keys: &[&str] = if has_mv {
        &[
            "controller_relation",
            "target_controller",
            "query",
            "exclude_source",
            "mana_value_filter",
        ]
    } else {
        &[
            "controller_relation",
            "target_controller",
            "query",
            "exclude_source",
        ]
    };
    require_exact_keys(selector, expected_keys, "destroy_all.set")?;
    if !selector["target_controller"].is_null() {
        return Err(err(
            "`destroy_all.set` requires `target_controller: null` (non-null target controller unsupported)",
        ));
    }

    if has_mv || has_counter_absence {
        if ctx.schema_version < 6 {
            return Err(err(
                "`destroy_all` mana_value_filter and counter_absence sweeps require schema_version >= 6",
            ));
        }
        let activated_sweep = has_counter_absence
            && !has_mv
            && is_event_zone(ctx, "activate", "battlefield")
            && has_sacrifice_source_cost(ctx)
            && ctx.has_capability(CAP_DESTROY_FIXED_SET)
            && ctx.has_capability(CAP_COUNTER_ABSENCE);
        let triggered_sweep = is_battlefield_trigger_event(ctx)
            && (!has_counter_absence || ctx.has_capability(CAP_COUNTER_ABSENCE))
            && (!has_mv || ctx.has_capability(CAP_MANA_VALUE_FILTER));
        if !is_spell_source(ctx) && !activated_sweep && !triggered_sweep {
            return Err(err(
                "`destroy_all` filtered sweep requires a resolving spell, sacrifice-source activated sweep, or admitted battlefield trigger",
            ));
        }
        if has_counter_absence && !ctx.has_capability(CAP_COUNTER_ABSENCE) {
            return Err(err(
                "`destroy_all` counter_absence requires capability `state_query.permanent.counter_absence`",
            ));
        }
        if has_mv && !ctx.has_capability(CAP_MANA_VALUE_FILTER) {
            return Err(err(
                "`destroy_all` mana_value_filter requires capability `state_query.permanent.mana_value_filter`",
            ));
        }
    }

    let relation = parse_controller_relation(
        req_str(selector, "controller_relation", "destroy_all.set")?,
        "destroy_all.set",
    )?;
    let exclude_source = req_bool(selector, "exclude_source", "destroy_all.set")?;
    if source_incarnation_exclusion && !exclude_source {
        return Err(err(
            "`destroy_all` `source_incarnation_exclusion_version: 1` requires `set.exclude_source: true`",
        ));
    }
    let mut predicate = lower_object_predicate(
        &selector["query"],
        &[Zone::Battlefield],
        relation,
        exclude_source,
        ctx.schema_version,
        false,
        has_counter_absence,
    )?;
    if has_mv {
        predicate.mana_value = Some(lower_mana_value_filter(&selector["mana_value_filter"])?);
    }

    Ok(DestructionBatch {
        recipients: RecipientRef::Battlefield { predicate },
        regeneration,
    })
}

fn lower_followup_scope(
    ctx: &LoweringContext<'_>,
    scope_obj: &Map<String, Value>,
) -> LoweringResult<ObjectPredicate> {
    require_allowed_keys(
        scope_obj,
        &[
            "controller_relation",
            "target_controller",
            "query",
            "exclude_source",
            "mana_value_filter",
        ],
        "destroy_all.followup.scope",
    )?;
    if scope_obj
        .get("target_controller")
        .is_some_and(|v| !v.is_null())
    {
        return Err(err(
            "`destroy_all.followup.scope` requires null `target_controller`",
        ));
    }
    let relation = parse_controller_relation(
        req_str(scope_obj, "controller_relation", "destroy_all.followup.scope")?,
        "destroy_all.followup.scope",
    )?;
    let exclude_source = match scope_obj.get("exclude_source") {
        None => false,
        Some(v) => v.as_bool().ok_or_else(|| {
            err("`destroy_all.followup.scope` requires boolean `exclude_source` when present")
        })?,
    };
    let query = scope_obj
        .get("query")
        .ok_or_else(|| err("`destroy_all.followup.scope` requires object field `query`"))?;
    let has_counter_absence = query
        .as_object()
        .and_then(|q| q.get("state_predicate"))
        .and_then(Value::as_object)
        .is_some_and(|sp| sp.contains_key("counter_absence"));
    let mut predicate = lower_object_predicate(
        query,
        &[Zone::Battlefield],
        relation,
        exclude_source,
        ctx.schema_version,
        false,
        has_counter_absence,
    )?;
    if let Some(mv) = scope_obj.get("mana_value_filter") {
        predicate.mana_value = Some(lower_mana_value_filter(mv)?);
    }
    predicate.validate().map_err(|e| err(e.to_string()))?;
    Ok(predicate)
}

fn lower_destroy_all_with_followup(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    use crate::lowering::instructions::zone_moves::destruction_destroy_regen::DestroyAllFollowupKind;

    let spec = crate::lowering::instructions::zone_moves::destruction_destroy_regen::parse_destroy_all_spec(map, ctx.schema_version)?;
    let selector = spec
        .set
        .as_object()
        .ok_or_else(|| err("`destroy_all` requires object field `set`"))?;
    let scope_obj = spec
        .followup
        .scope
        .as_object()
        .ok_or_else(|| err("`destroy_all.followup.scope` must be an object"))?;
    let scope = lower_followup_scope(ctx, scope_obj)?;
    let schema_ok = match &spec.followup.effect {
        DestroyAllFollowupKind::LifeDelta { .. }
        | DestroyAllFollowupKind::Draw { .. }
        | DestroyAllFollowupKind::PlaceCounters { .. } => spec.followup.schema_version == 1,
        DestroyAllFollowupKind::CreateToken { .. } => {
            matches!(spec.followup.schema_version, 1 | 2 | 5)
        }
        DestroyAllFollowupKind::DestroyedPermanentBlackGreenAllocation => {
            spec.followup.schema_version == 3
        }
        DestroyAllFollowupKind::AffectedArtifactControllerManaValueLife => {
            spec.followup.schema_version == 6
        }
        DestroyAllFollowupKind::DestroyedCreaturesControllerLifeLoss => {
            spec.followup.schema_version == 8
        }
        DestroyAllFollowupKind::ReturnCommittedBlackZombieExileSpell => {
            spec.followup.schema_version == 9
        }
    };
    if !schema_ok {
        return Err(err(format!(
            "`destroy_all.followup` schema_version {} is unsupported for followup kind",
            spec.followup.schema_version
        )));
    }
    let batch = lower_destroy_all_batch(ctx, selector, false, spec.regeneration)?;
    let followup = match spec.followup.effect {
        DestroyAllFollowupKind::LifeDelta { delta, player } => {
            if player != "$controller" || delta <= 0 {
                return Err(err(
                    "`destroy_all` life followup only supports positive `delta` for `\"$controller\"`",
                ));
            }
            DestroyAllFollowup::GainLifePerDestroyed {
                multiplier: delta as u32,
            }
        }
        DestroyAllFollowupKind::Draw {
            count,
            player,
            private,
        } => {
            if player != "$controller" || !private || count == 0 {
                return Err(err(
                    "`destroy_all` draw followup requires positive `count`, `player: \"$controller\"`, and `private: true`",
                ));
            }
            DestroyAllFollowup::DrawPerDestroyed { amount: count }
        }
        DestroyAllFollowupKind::PlaceCounters {
            amount,
            card,
            counter,
            source,
        } => {
            if amount == 0 || card != "$source.zone_object" || source != "$source" {
                return Err(err(
                    "`destroy_all` place_counters followup requires positive `amount`, `card: \"$source.zone_object\"`, and `source: \"$source\"`",
                ));
            }
            let counter_kind = crate::lowering::quantities::lower_counter_kind(&counter, ctx.schema_version)?;
            DestroyAllFollowup::AddSourceCountersPerDestroyed {
                counter: counter_kind,
                amount,
            }
        }
        DestroyAllFollowupKind::CreateToken { token } => {
            let tok_map = token
                .as_object()
                .ok_or_else(|| err("`destroy_all` create_token followup must be an object"))?;
            if str_field(tok_map, "controller") != Some("$controller") {
                return Err(err(
                    "`destroy_all` create_token followup requires `controller: \"$controller\"`",
                ));
            }
            if tok_map.get("quantity").and_then(Value::as_u64) != Some(1) {
                return Err(err(
                    "`destroy_all` create_token followup requires `quantity: 1`",
                ));
            }
            let tapped = match tok_map.get("tapped") {
                None => false,
                Some(v) => v.as_bool().ok_or_else(|| {
                    err("`destroy_all` create_token followup `tapped` must be boolean")
                })?,
            };
            let mut token_definition = tok_map.clone();
            token_definition.remove("tapped");
            let token_def = crate::lowering::tokens::lower_fixed_token(
                ctx, &Value::Object(token_definition),
            )?;
            let token_id = crate::lowering::tokens::register_token(derivatives, token_def);
            DestroyAllFollowup::CreateTokenPerDestroyed {
                token: token_id,
                tapped,
            }
        }
        DestroyAllFollowupKind::DestroyedPermanentBlackGreenAllocation => {
            DestroyAllFollowup::CullingRitualMana
        }
        DestroyAllFollowupKind::AffectedArtifactControllerManaValueLife => {
            DestroyAllFollowup::SeedsOfInnocenceLife
        }
        DestroyAllFollowupKind::DestroyedCreaturesControllerLifeLoss => {
            DestroyAllFollowup::DeadlyTempestLifeLoss
        }
        DestroyAllFollowupKind::ReturnCommittedBlackZombieExileSpell => {
            DestroyAllFollowup::NecromanticSelectionReturn
        }
    };
    let op = Operation::DestroyAllWithFollowup {
        batch,
        scope,
        followup,
    };
    op.validate().map_err(|e| err(e.to_string()))?;
    Ok(op)
}

/// Closed lowerer for `"destroy_all"`.
///
/// Lowers closed battlefield `set` selectors (including V6+ `mana_value_filter` and
/// `counter_absence` sweeps when capability-gated) into `Operation::DestructionBatch`,
/// and V6+ `followup` selectors into `Operation::DestroyAllWithFollowup`.
/// The destroy clause is independent of the subsequent controller untap restriction.
pub(crate) fn is_all_creature_destroy_clause(ctx: &LoweringContext<'_>, value: &Value) -> bool {
    use _np_rules_native::game::artifacts::CardType;
    let Some(map) = value.as_object() else { return false; };
    if str_field(map,"op") != Some("destroy_all") { return false; }
    matches!(lower_destroy_all(&ctx.for_instruction(0), map, &[], &mut Vec::new()),
        Ok(Operation::DestructionBatch { batch }) if batch == DestructionBatch {
            recipients: RecipientRef::Battlefield { predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield], types_all: vec![CardType::Creature],
                ..ObjectPredicate::default()
            } },
            regeneration: RegenerationPolicy::Allowed,
        })
}

pub(crate) fn lower_destroy_all(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 3 || !targets.is_empty() {
        return Err(err(
            "`destroy_all` requires schema_version >= 3 and no targets",
        ));
    }
    if ctx.schema_version >= 6 && map.contains_key("followup") {
        return lower_destroy_all_with_followup(ctx, map, derivatives);
    }
    require_allowed_keys(
        map,
        &[
            "op",
            "source",
            "set",
            "regeneration_prohibited",
            "source_incarnation_exclusion_version",
        ],
        "destroy_all",
    )?;
    if !is_source_binding(req_str(map, "source", "destroy_all")?) {
        return Err(err(
            "`destroy_all` requires `source` to be `\"$source\"` or `\"$source.zone_object\"`",
        ));
    }
    let source_incarnation_exclusion = match map.get("source_incarnation_exclusion_version") {
        None => false,
        Some(v) if v.as_u64() == Some(1) => true,
        Some(_) => {
            return Err(err(
                "`destroy_all` requires `source_incarnation_exclusion_version` to be `1` when present",
            ));
        }
    };
    let regeneration = parse_regeneration(map, "destroy_all")?;
    let selector = map
        .get("set")
        .and_then(Value::as_object)
        .ok_or_else(|| err("`destroy_all` requires object field `set`"))?;
    let batch = lower_destroy_all_batch(ctx, selector, source_incarnation_exclusion, regeneration)?;
    Ok(Operation::DestructionBatch { batch })
}


#[cfg(test)]
pub(crate) mod tests {
    use _np_rules_native::game::artifacts::CardType;
    use _np_rules_native::game::artifacts::object_predicate::ObjectPredicate;
    use _np_rules_native::game::artifacts::instruction::PublicZoneSelection;
    use super::*;
    use _np_rules_native::game::artifacts::instruction::{
        PublicZoneRelationAxis, PublicZoneSeatScope,
    };
    use crate::lowering::input::{AbilityIR, CardProgram, CardRecord, FaceIR};
    // [refactor] split from w8_power_damage_ext
    use super::super::bounce::lower_bounce;
    use super::super::exile::{lower_exile_all, lower_move_public_zone_set};
    use serde_json::json;
    #[test]
    fn targeted_artifact_destruction_counts_only_committed_artifacts_for_treasure() {
        use _np_rules_native::game::artifacts::instruction::DestroyAllFollowup;
        let effect = json!({"op":"destroy","card":"$target.0","followup":{"schema_version":1,"token":{
            "op":"create_token","controller":"$controller","name":"Treasure Token","quantity":1,
            "characteristics":{"type_line":"Token Artifact — Treasure","literal_token_name_version":1,
                "activated_ability_profile":"tap_sac_any_color_mana_v1",
                "display_text":"{T}, Sacrifice this token: Add one mana of any color."}
        }}});
        let (record, mut program) = make_ctx_data("resolve","stack",vec![
            "mana.activated.fixed_output","permanent.destroy.effect",
            "permanent.destroy.target_artifact_treasure_result","token.creation.fixed_definition",
            "target.revalidate_resolution",
        ],vec![effect]);
        let targets = [TargetRequirement::Object { predicate: ObjectPredicate {
            zones: vec![Zone::Battlefield], types_any: vec![CardType::Artifact, CardType::Land],
            ..ObjectPredicate::default()
        }}];
        let lower = |program: &CardProgram| {
            let ctx = LoweringContext::new(&record, program, 6).for_ability(&program.abilities[0])
                .unwrap().for_instruction(0);
            let mut derivatives = Vec::new();
            let operation = crate::lowering::instructions::lower_instruction_with_derivatives(
                &ctx, &program.abilities[0].effects[0], &targets, &mut derivatives,
            )?;
            Ok::<_, crate::lowering::context::LoweringError>((operation, derivatives))
        };
        let (operation, derivatives) = lower(&program).unwrap();
        let [derivative] = derivatives.as_slice() else { panic!("one Treasure derivative") };
        assert_eq!(derivative.parent_ability, program.abilities[0].key);
        assert!(matches!(operation, Operation::DestroyAllWithFollowup {
            batch: DestructionBatch { recipients: RecipientRef::AnnouncedTarget { slot:0 },.. },
            scope, followup: DestroyAllFollowup::CreateTokenPerDestroyed { token, tapped:false },
        } if scope.types_all == [CardType::Artifact] && token == derivative.id));
        program.abilities[0].effects[0]["followup"]["token"]["quantity"] = json!(2);
        assert!(lower(&program).is_err());
    }

    #[test]
    fn tapped_creature_requirement_is_a_destruction_result_guard() {
        use _np_rules_native::game::artifacts::instruction::CreatureDestructionCondition;
        let effect = json!({"op":"destroy","card":"$target.0",
            "conditional_destroy_target_state":1,"target_condition":{"has_any_counter":false,
                "queries_any":[{"colors_all":[],"colors_any":[],"controller":null,"exclude_ref":null,
                    "excluded_types":[],"include_phased_out":false,"keywords_all":[],"known_to_actor":null,
                    "owner":null,"subtypes_all":[],"supertypes_all":[],"tapped":true,
                    "token":null,"types_all":["creature"],"types_any":[],"zones":["battlefield"]}]}});
        let (record, mut program) = make_ctx_data("spell.cast","battlefield",vec![
            "permanent.destroy.effect","target.revalidate_resolution",
            "continuous.resolution.temporary_target_interactions","effect.choice.optional_fixed",
        ],vec![effect]);
        let lower = |program: &CardProgram| {
            let ctx = LoweringContext::new(&record, program, 6).for_ability(&program.abilities[0]).unwrap();
            lower_destroy(&ctx, program.abilities[0].effects[0].as_object().unwrap(),
                &[TargetRequirement::Creature], &mut vec![])
        };
        assert_eq!(lower(&program).unwrap(), Operation::DestroyCreatureIf {
            target:0,condition:CreatureDestructionCondition::Tapped,
        });
        program.abilities[0].effects[0]["target_condition"]["queries_any"][0]["tapped"] = json!(false);
        assert!(lower(&program).is_err());
    }

    #[test]
    fn revolt_destruction_checks_threshold_at_resolution_and_rejects_wrong_sources() {
        use _np_rules_native::game::artifacts::instruction::CreatureDestructionCondition;
        let effect = json!({"op":"destroy","card":"$target.0","revolt_mana_value_destruction_version":1});
        let (record, mut program) = make_ctx_data("resolve","stack",vec![
            "condition.history.fixed_public_query","permanent.destroy.effect",
            "permanent.destroy.revolt_mana_value","target.revalidate_resolution"
        ],vec![effect.clone()]);
        let lower = |program: &CardProgram, targets: &[TargetRequirement]| {
            let ctx = LoweringContext::new(&record, program, 6).for_ability(&program.abilities[0]).unwrap();
            lower_destroy(&ctx, program.abilities[0].effects[0].as_object().unwrap(), targets, &mut vec![])
        };
        assert_eq!(lower(&program,&[TargetRequirement::Creature]).unwrap(),
            Operation::DestroyCreatureIf {
                target:0, condition: CreatureDestructionCondition::ManaValueWithBattlefieldDeparture {
                    maximum:2, raised_maximum:4,
                },
            });
        assert!(lower(&program,&[TargetRequirement::Player]).is_err());
        program.abilities[0].effects[0]["revolt_mana_value_destruction_version"] = json!(2);
        assert!(lower(&program,&[TargetRequirement::Creature]).is_err());
    }

    pub(crate) fn make_ctx_data(
        event: &str,
        zone: &str,
        caps: Vec<&str>,
        effects: Vec<Value>,
    ) -> (CardRecord, CardProgram) {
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
            effects,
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


    pub(crate) fn as_map(v: &Value) -> &Map<String, Value> {
        v.as_object().expect("test JSON must be an object")
    }


    #[test]
    fn destruction_followup_preserves_tapped_token_entry() {
        let creatures = json!({
            "controller_relation": "any", "target_controller": null, "exclude_source": false,
            "query": { "zones": ["battlefield"], "types_all": ["creature"] }
        });
        let mut node = json!({
            "op": "destroy_all", "source": "$source", "set": creatures,
            "followup": {
                "schema_version": 1,
                "scope": {
                    "controller_relation": "any", "target_controller": null, "exclude_source": false,
                    "query": {"zones": ["battlefield"], "types_all": ["creature"], "token": false}
                },
                "effect": {
                    "op": "create_token", "controller": "$controller", "name": "Treasure Token",
                    "quantity": 1, "tapped": true, "characteristics": {
                        "type_line": "Token Artifact \u{2014} Treasure", "literal_token_name_version": 1,
                        "activated_ability_profile": "tap_sac_any_color_mana_v1",
                        "display_text": "{T}, Sacrifice this token: Add one mana of any color."
                    }
                }
            }
        });
        let (rec, prog) = make_ctx_data("resolve", "stack", vec![
            "mana.activated.fixed_output", "permanent.destroy.fixed_set",
            "permanent.destroy.result_quantity", "token.creation.fixed_definition",
        ], vec![node.clone()]);
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base.for_ability(&prog.abilities[0]).unwrap().for_instruction(0);
        let mut tokens = Vec::new();
        assert!(matches!(lower_destroy_all(&ctx, as_map(&node), &[], &mut tokens).unwrap(),
            Operation::DestroyAllWithFollowup {
                followup: DestroyAllFollowup::CreateTokenPerDestroyed { tapped: true, .. }, ..
            }
        ));
        assert_eq!(tokens.len(), 1);
        assert_eq!(tokens[0].card_types, [CardType::Artifact]);
        assert_eq!(tokens[0].subtypes, ["treasure"]);
        use _np_rules_native::game::artifacts::{AbilityKind, ActivationResult, ManaColor, ManaColorDomain, ManaOutput};
        assert!(matches!(tokens[0].abilities.as_slice(), [ability]
            if matches!(&ability.kind, AbilityKind::Activated { activation }
                if activation.cost.tap_source && activation.cost.sacrifice_source
                    && matches!(&activation.result,
                        ActivationResult::Mana(ManaOutput::OneFrom(ManaColorDomain::FixedColors(colors)))
                        if colors.as_slice() == [ManaColor::White, ManaColor::Blue, ManaColor::Black,
                            ManaColor::Red, ManaColor::Green]))));
        let mut invalid_treasure = node.clone();
        invalid_treasure["followup"]["effect"]["characteristics"]["type_line"] =
            serde_json::json!("Token Artifact - Treasure");
        assert!(lower_destroy_all(&ctx, as_map(&invalid_treasure), &[], &mut tokens).is_err());
        node["followup"]["effect"]["tapped"] = serde_json::json!("true");
        assert!(lower_destroy_all(&ctx, as_map(&node), &[], &mut tokens).is_err());
    }

    #[test]
    fn destroy_all_followup_rejects_incoherent_or_unknown_count_contracts() {
        let (rec, prog) = make_ctx_data("resolve", "stack", vec![], vec![]);
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base.for_ability(&prog.abilities[0]).unwrap().for_instruction(0);
        let creatures = json!({
            "controller_relation": "any",
            "target_controller": null,
            "exclude_source": false,
            "query": { "zones": ["battlefield"], "types_all": ["creature"] }
        });
        let node = json!({
            "op": "destroy_all",
            "source": "$source",
            "set": creatures.clone(),
            "followup": {
                "schema_version": 1,
                "scope": creatures,
                "effect": { "op": "life", "delta": 1, "player": "$controller" }
            }
        });
        let lower = |value: &Value| lower_destroy_all(&ctx, as_map(value), &[], &mut Vec::new());
        assert!(lower(&node).is_ok());
        for version in [2, 3, 5, 6, 8, 9] {
            let mut invalid = node.clone();
            invalid["followup"]["schema_version"] = json!(version);
            assert!(lower(&invalid).is_err(), "wrong life contract v{version}");
        }
        for (key, value) in [
            ("controller_relation", json!("stranger")),
            ("unrecognized", json!(true)),
            ("query", json!({"zones":["graveyard"],"types_all":["creature"]})),
            ("query", json!({"zones":["battlefield"],"token":"false"})),
        ] {
            let mut invalid = node.clone();
            invalid["followup"]["scope"][key] = value;
            assert!(lower(&invalid).is_err(), "invalid {key} must not be dropped");
        }
    }

    #[test]
    fn destroy_and_destroy_all_lower_and_fail_closed() {
        let (rec, prog) = make_ctx_data("resolve", "stack", vec![], vec![]);
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        let mut derivs = Vec::new();

        let d = json!({
            "op": "destroy",
            "card": "$target.0",
            "regeneration_prohibited": true,
        });
        assert_eq!(
            lower_destroy(
                &ctx,
                as_map(&d),
                &[TargetRequirement::Creature],
                &mut derivs
            )
            .unwrap(),
            Operation::DestructionBatch {
                batch: DestructionBatch {
                    recipients: RecipientRef::AnnouncedTarget { slot: 0 },
                    regeneration: RegenerationPolicy::Prohibited,
                },
            }
        );

        let d_bad = json!({
            "op": "destroy",
            "card": "$target.0",
            "regeneration_prohibited": false,
        });
        assert!(
            lower_destroy(
                &ctx,
                as_map(&d_bad),
                &[TargetRequirement::Creature],
                &mut derivs
            )
            .is_err()
        );

        let da = json!({
            "op": "destroy_all",
            "source": "$source",
            "set": {
                "controller_relation": "opponent",
                "target_controller": null,
                "exclude_source": false,
                "query": { "zones": ["battlefield"], "types_all": ["creature"] },
            },
        });
        assert!(matches!(
            lower_destroy_all(&ctx, as_map(&da), &[], &mut derivs).unwrap(),
            Operation::DestructionBatch {
                batch: DestructionBatch {
                    recipients: RecipientRef::Battlefield { .. },
                    regeneration: RegenerationPolicy::Allowed,
                },
            }
        ));
    }


    #[test]
    fn wave7b_mpzs_sv2_sv12_sv15_and_destroy_all_source_incarnation_exclusion() {
        let (rec, prog) = make_ctx_data("resolve", "stack", vec![], vec![]);
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        let mut derivs = Vec::new();

        // sv=2 graveyard -> hand with null battlefield_controller and false battlefield_tapped
        let sv2 = json!({
            "op": "move_public_zone_set",
            "source": "$source",
            "set": {
                "schema_version": 2,
                "origin": "graveyard",
                "destination": "hand",
                "relation_axis": "owner",
                "seat_relation": "actor",
                "target_seat": null,
                "exclude_source": false,
                "battlefield_controller": null,
                "battlefield_tapped": false,
                "query": { "zones": ["graveyard"], "types_all": ["enchantment"] },
            },
        });
        assert!(matches!(
            lower_move_public_zone_set(&ctx, as_map(&sv2), &[], &mut derivs).unwrap(),
            Operation::MovePublicZoneSet {
                selection: PublicZoneSelection::Filtered {
                    origin: Zone::Graveyard,
                    destination: Zone::Hand,
                    axis: PublicZoneRelationAxis::Owner,
                    scope: PublicZoneSeatScope::Actor,
                    exclude_source: false,
                    ..
                },
            }
        ));

        // Non-null battlefield_controller or battlefield_tapped: true must fail closed
        let sv2_tapped = json!({
            "op": "move_public_zone_set",
            "source": "$source",
            "set": {
                "schema_version": 2,
                "origin": "graveyard",
                "destination": "hand",
                "relation_axis": "owner",
                "seat_relation": "actor",
                "target_seat": null,
                "exclude_source": false,
                "battlefield_controller": null,
                "battlefield_tapped": true,
                "query": { "zones": ["graveyard"] },
            },
        });
        assert!(lower_move_public_zone_set(&ctx, as_map(&sv2_tapped), &[], &mut derivs).is_err());

        // sv=17 ("from battlefield this turn" hidden clause) must fail closed
        let sv17 = json!({
            "op": "move_public_zone_set",
            "source": "$source",
            "set": {
                "schema_version": 17,
                "origin": "graveyard",
                "destination": "hand",
                "relation_axis": "owner",
                "seat_relation": "actor",
                "target_seat": null,
                "exclude_source": false,
                "battlefield_controller": null,
                "battlefield_tapped": false,
                "query": { "zones": ["graveyard"], "types_any": ["creature"] },
            },
        });
        assert!(lower_move_public_zone_set(&ctx, as_map(&sv17), &[], &mut derivs).is_err());

        // sv=15 target player exiles all land cards from their graveyard (Mudhole shape)
        let sv15 = json!({
            "op": "move_public_zone_set",
            "source": "$source",
            "set": {
                "schema_version": 15,
                "origin": "graveyard",
                "destination": "exile",
                "relation_axis": "owner",
                "seat_relation": "target_player",
                "target_seat": "$target.0",
                "exclude_source": false,
                "query": { "zones": ["graveyard"], "types_all": ["land"] },
            },
        });
        assert!(matches!(
            lower_move_public_zone_set(
                &ctx,
                as_map(&sv15),
                &[TargetRequirement::Player],
                &mut derivs,
            )
            .unwrap(),
            Operation::MovePublicZoneSet {
                selection: PublicZoneSelection::Filtered {
                    origin: Zone::Graveyard,
                    destination: Zone::Exile,
                    axis: PublicZoneRelationAxis::Owner,
                    scope: PublicZoneSeatScope::TargetPlayer { slot: 0 },
                    exclude_source: false,
                    ..
                },
            }
        ));

        // destroy_all with source_incarnation_exclusion_version: 1 and exclude_source: true
        let da_inc = json!({
            "op": "destroy_all",
            "source": "$source.zone_object",
            "source_incarnation_exclusion_version": 1,
            "set": {
                "controller_relation": "any",
                "target_controller": null,
                "exclude_source": true,
                "query": { "zones": ["battlefield"] },
            },
        });
        assert!(matches!(
            lower_destroy_all(&ctx, as_map(&da_inc), &[], &mut derivs).unwrap(),
            Operation::DestructionBatch {
                batch: DestructionBatch {
                    recipients: RecipientRef::Battlefield { .. },
                    regeneration: RegenerationPolicy::Allowed,
                },
            }
        ));

        let da_inc_bad = json!({
            "op": "destroy_all",
            "source": "$source.zone_object",
            "source_incarnation_exclusion_version": 1,
            "set": {
                "controller_relation": "any",
                "target_controller": null,
                "exclude_source": false,
                "query": { "zones": ["battlefield"] },
            },
        });
        assert!(lower_destroy_all(&ctx, as_map(&da_inc_bad), &[], &mut derivs).is_err());
    }


    #[test]
    fn wave7o_destroy_accepts_object_alternatives_and_keeps_dynamic_gaps_closed() {
        let (rec, prog) = make_ctx_data("resolve", "stack", vec![], vec![]);
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        let mut derivs = Vec::new();

        // Single-slot ObjectAlternatives (Embrace Oblivion / Atraxa's Fall / Stream of Acid shape)
        let alt_target = TargetRequirement::ObjectAlternatives {
            predicates: vec![
                ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    types_all: vec![CardType::Creature],
                    ..ObjectPredicate::default()
                },
                ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    types_all: vec![CardType::Artifact],
                    ..ObjectPredicate::default()
                },
            ],
        };
        let d_alt = json!({ "op": "destroy", "card": "$target.0" });
        assert_eq!(
            lower_destroy(
                &ctx,
                as_map(&d_alt),
                std::slice::from_ref(&alt_target),
                &mut derivs
            )
            .unwrap(),
            Operation::DestructionBatch {
                batch: DestructionBatch {
                    recipients: RecipientRef::AnnouncedTarget { slot: 0 },
                    regeneration: RegenerationPolicy::Allowed,
                },
            }
        );

        // Non-battlefield ObjectAlternatives must still fail closed
        let gy_alt = TargetRequirement::ObjectAlternatives {
            predicates: vec![ObjectPredicate {
                zones: vec![Zone::Graveyard],
                ..ObjectPredicate::default()
            }],
        };
        assert!(lower_destroy(&ctx, as_map(&d_alt), &[gy_alt], &mut derivs).is_err());

        // Dynamic scalar mana_value_filter (Ratchet Bomb / Wave of Terror shape) stays closed
        let dynamic_da = json!({
            "op": "destroy_all",
            "source": "$source",
            "set": {
                "controller_relation": "any",
                "target_controller": null,
                "exclude_source": false,
                "mana_value_filter": {
                    "comparison": "equal",
                    "schema_version": 1,
                    "value": {
                        "kind": "scalar_effect_amount",
                        "origin": "source_characteristic",
                        "counter_name": "charge",
                        "coefficient": 1,
                        "schema_version": 2,
                    },
                },
                "query": { "zones": ["battlefield"], "excluded_types": ["land"] },
            },
        });
        assert!(lower_destroy_all(&ctx, as_map(&dynamic_da), &[], &mut derivs).is_err());

        // Bounce conditional draw / artifact counter & exile_all Mass Polymorph / airbend stay closed
        assert!(lower_bounce(
            &ctx,
            as_map(&json!({ "op": "bounce", "card": "$target.0", "return_draw_if_controlled_version": 1 })),
            &[TargetRequirement::Creature],
            &mut derivs,
        )
        .is_err());
        assert!(lower_bounce(
            &ctx,
            as_map(&json!({ "op": "bounce", "card": "$target.0", "return_artifact_counter_version": 1 })),
            &[TargetRequirement::Creature],
            &mut derivs,
        )
        .is_err());
        assert!(
            lower_exile_all(
                &ctx,
                as_map(&json!({ "op": "exile_all", "controlled_exile_creature_reveal": 1 })),
                &[],
                &mut derivs,
            )
            .is_err()
        );
        assert!(lower_exile_all(
            &ctx,
            as_map(&json!({ "op": "exile_all", "cards": "$targets", "airbend_selected_permanents": 4 })),
            &[TargetRequirement::Creature],
            &mut derivs,
        )
        .is_err());
    }


    #[test]
    fn wave7r_destroy_all_actor_relation_and_adjacent_rejects() {
        let (rec, prog) = make_ctx_data("resolve", "stack", vec![], vec![]);
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        let mut derivs = Vec::new();

        // ACCEPT: destroy_all with controller_relation: "actor" (Calming Verse shape)
        let da_actor = json!({
            "op": "destroy_all",
            "source": "$source",
            "set": {
                "controller_relation": "actor",
                "target_controller": null,
                "exclude_source": false,
                "query": { "zones": ["battlefield"], "types_all": ["enchantment"] },
            },
        });
        match lower_destroy_all(&ctx, as_map(&da_actor), &[], &mut derivs).unwrap() {
            Operation::DestructionBatch {
                batch:
                    DestructionBatch {
                        recipients: RecipientRef::Battlefield { predicate },
                        regeneration: RegenerationPolicy::Allowed,
                    },
            } => {
                assert_eq!(predicate.controller, ControllerRelation::ContextController);
                assert_eq!(predicate.types_all, vec![CardType::Enchantment]);
                assert_eq!(predicate.zones, vec![Zone::Battlefield]);
            }
            other => panic!("unexpected operation: {other:?}"),
        }

        // REJECT: destroy_all with target_player / non-null target_controller (Primeval Light / Ajani Vengeant)
        let da_target_player = json!({
            "op": "destroy_all",
            "source": "$source",
            "set": {
                "controller_relation": "target_player",
                "target_controller": "$target.0",
                "exclude_source": false,
                "query": { "zones": ["battlefield"], "types_all": ["enchantment"] },
            },
        });
        assert!(lower_destroy_all(&ctx, as_map(&da_target_player), &[], &mut derivs).is_err());

        // REJECT: destroy_all with kicked_entry_destruction (Desolation Angel / Desolation Giant)
        let da_kicked = json!({
            "op": "destroy_all",
            "source": "$source",
            "kicked_entry_destruction": 1,
            "set": {
                "controller_relation": "actor",
                "target_controller": null,
                "exclude_source": false,
                "query": { "zones": ["battlefield"], "types_all": ["land"] },
            },
        });
        assert!(lower_destroy_all(&ctx, as_map(&da_kicked), &[], &mut derivs).is_err());

        // REJECT: exile_all airbend_other_creatures (Avatar's Wrath)
        assert!(
            lower_exile_all(
                &ctx,
                as_map(&json!({ "op": "exile_all", "airbend_other_creatures": 1 })),
                &[],
                &mut derivs,
            )
            .is_err()
        );

        // REJECT: move_public_zone_set seat_relation: "target_players" (Stonespeaker Crystal)
        let mpzs_multi = json!({
            "op": "move_public_zone_set",
            "source": "$source",
            "set": {
                "schema_version": 1,
                "origin": "graveyard",
                "destination": "exile",
                "relation_axis": "owner",
                "seat_relation": "target_players",
                "target_seat": null,
                "exclude_source": false,
                "query": { "zones": ["graveyard"] },
            },
        });
        assert!(lower_move_public_zone_set(&ctx, as_map(&mpzs_multi), &[], &mut derivs).is_err());

        // REJECT: move_public_zone_set with same_name_target (Echoing Return / Echoing Truth / Sever the Bloodline)
        let mpzs_same_name = json!({
            "op": "move_public_zone_set",
            "source": "$source",
            "set": {
                "schema_version": 6,
                "origin": "graveyard",
                "destination": "hand",
                "relation_axis": "owner",
                "seat_relation": "actor",
                "target_seat": null,
                "exclude_source": false,
                "same_name_target": "$target.0",
                "query": { "zones": ["graveyard"] },
            },
        });
        assert!(
            lower_move_public_zone_set(&ctx, as_map(&mpzs_same_name), &[], &mut derivs).is_err()
        );
    }


    #[test]
    fn received_damage_destruction_preserves_declared_regeneration_policy() {
        use _np_rules_native::game::artifacts::instruction::EventObjectRef;
        let raw = json!({"op":"destroy","card":"$event.permanent_object","regeneration_prohibited":true});
        let (record, mut program) = make_ctx_data("damage.received","battlefield",vec![
            "resolution.event_object.fixed_result",
            "permanent.destroy.regeneration_prohibition",
        ],vec![raw.clone()]);
        let lower = |program: &CardProgram, raw: &Value| {
            let base = LoweringContext::new(&record,program,6);
            let ctx = base.for_ability(&program.abilities[0]).unwrap().for_instruction(0);
            lower_destroy(&ctx,as_map(raw),&[],&mut vec![])
        };
        assert_eq!(lower(&program,&raw).unwrap(),Operation::DestroyEventObject {
            ref_kind: EventObjectRef::DamagedPermanent,regeneration: RegenerationPolicy::Prohibited,
        });
        let mut forged = raw.clone();
        forged["regeneration_prohibited"] = json!(false);
        assert!(lower(&program,&forged).is_err());
        program.abilities[0].capability_dependencies.retain(|cap| cap != "permanent.destroy.regeneration_prohibition");
        assert!(lower(&program,&raw).is_err());
    }

    #[test]
    fn wave8m_w8_hooks_validate_and_fail_closed_cleanly() {
        let (rec, prog) = make_ctx_data("resolve", "stack", vec![], vec![]);
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        let mut derivs = Vec::new();

        // event-bound ref lowers to Operation::DestroyEventObject (P66)
        let event_destroy = json!({
            "op": "destroy",
            "card": "$event.damaged_permanent",
            "regeneration_prohibited": true,
        });
        assert!(matches!(
            lower_destroy(&ctx, as_map(&event_destroy), &[], &mut derivs).unwrap(),
            Operation::DestroyEventObject {
                regeneration: RegenerationPolicy::Prohibited,
                ..
            }
        ));

        // w8_inst_destroy_regen::parse_destroy_spec: source_attachment lowers to DestroySourceAttachment
        let attach_destroy = json!({
            "op": "destroy",
            "card": {
                "kind": "source_attachment",
                "relation": "enchanted_object",
                "required_card_type": "creature",
                "schema_version": 1,
            },
        });
        assert_eq!(
            lower_destroy(&ctx, as_map(&attach_destroy), &[], &mut derivs).unwrap(),
            Operation::DestroySourceAttachment {
                relation: _np_rules_native::game::artifacts::instruction::SourceAttachmentRelation::EnchantedObject,
                required_card_type: Some(CardType::Creature),
            }
        );

        // The Demon replacement requires the source's own entry and an attacking target.
        let fu_destroy = json!({
            "op": "destroy",
            "card": "$target.0",
            "followup": {
                "kind": "destroy_subtype_exile",
                "schema_version": 1,
                "subtype": "demon",
            },
        });
        let err_fu = lower_destroy(
            &ctx,
            as_map(&fu_destroy),
            &[TargetRequirement::Creature],
            &mut derivs,
        )
        .unwrap_err();
        let entry_error = "entry removal requires the exact attacking creature and Demon replacement";
        assert_eq!(err_fu.message, entry_error);

        use _np_rules_native::game::artifacts::CombatStateFilter;
        use _np_rules_native::game::artifacts::instruction_path::EffectCondition;
        use _np_rules_native::game::artifacts::quantity::PublicCondition;
        let (entry_record, mut entry_program) = make_ctx_data(
            "permanent.enter.self", "battlefield",
            vec!["permanent.destroy.conditional_subtype_exile", "permanent.destroy.effect",
                "permanent.exile.effect", "target.revalidate_resolution"],
            vec![fu_destroy.clone()],
        );
        let ability = &mut entry_program.abilities[0];
        ability.target_schema = Some(json!({"categories":["permanent"],"count":1,
            "combat_state":"attacking","types_any":["creature"],"zones":["battlefield"]}));
        let entry_ctx = LoweringContext::new(&entry_record, &entry_program, 6)
            .for_ability(&entry_program.abilities[0]).unwrap().for_instruction(0);
        let mut target = ObjectPredicate {
            zones: vec![Zone::Battlefield], types_any: vec![CardType::Creature],
            combat_state: Some(CombatStateFilter::Attacking), ..Default::default()
        };
        let lower_entry = |predicate: ObjectPredicate| lower_destroy(
            &entry_ctx, as_map(&fu_destroy), &[TargetRequirement::Object { predicate }], &mut Vec::new(),
        );
        assert_eq!(lower_entry(target.clone()).unwrap(), Operation::Conditional {
            condition: EffectCondition::PublicCondition(PublicCondition::TargetMatches {
                slot: 0,
                predicate: ObjectPredicate {
                    zones: vec![Zone::Battlefield], subtypes_all: vec!["demon".into()],
                    ..Default::default()
                },
            }),
            then_body: vec![Operation::Exile { target: 0 }],
            else_body: vec![Operation::Destroy { target: 0 }],
        });
        target.combat_state = None;
        assert_eq!(lower_entry(target).unwrap_err().message, entry_error);

        // w8_inst_destroy_regen::parse_destroy_all_spec: followup lowers into DestroyAllWithFollowup
        let da_fu = json!({
            "op": "destroy_all",
            "source": "$source",
            "set": {
                "controller_relation": "any",
                "target_controller": null,
                "exclude_source": false,
                "query": { "zones": ["battlefield"], "types_any": ["artifact", "enchantment"] }
            },
            "followup": {
                "schema_version": 1,
                "scope": {
                    "controller_relation": "any",
                    "target_controller": null,
                    "exclude_source": false,
                    "query": { "zones": ["battlefield"] }
                },
                "effect": { "op": "life", "delta": 2, "player": "$controller" },
            },
        });
        assert_eq!(
            lower_destroy_all(&ctx, as_map(&da_fu), &[], &mut derivs).unwrap(),
            Operation::DestroyAllWithFollowup {
                batch: DestructionBatch {
                    recipients: RecipientRef::Battlefield {
                        predicate: ObjectPredicate {
                            zones: vec![Zone::Battlefield],
                            types_any: vec![CardType::Artifact, CardType::Enchantment],
                            ..ObjectPredicate::default()
                        },
                    },
                    regeneration: RegenerationPolicy::Allowed,
                },
                followup: DestroyAllFollowup::GainLifePerDestroyed { multiplier: 2 },
                scope: ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    ..ObjectPredicate::default()
                },
            }
        );

        let da_fu_draw = json!({
            "op": "destroy_all",
            "source": "$source",
            "regeneration_prohibited": true,
            "set": {
                "controller_relation": "any",
                "target_controller": null,
                "exclude_source": false,
                "query": { "zones": ["battlefield"], "types_all": ["creature"] }
            },
            "followup": {
                "schema_version": 1,
                "scope": {
                    "controller_relation": "any",
                    "target_controller": null,
                    "exclude_source": false,
                    "query": { "zones": ["battlefield"], "types_all": ["creature"] }
                },
                "effect": { "op": "draw", "count": 1, "player": "$controller", "private": true },
            },
        });
        assert!(matches!(
            lower_destroy_all(&ctx, as_map(&da_fu_draw), &[], &mut derivs).unwrap(),
            Operation::DestroyAllWithFollowup {
                batch: DestructionBatch { regeneration: RegenerationPolicy::Prohibited, .. },
                followup: DestroyAllFollowup::DrawPerDestroyed { amount: 1 },
                ..
            }
        ));

        let da_fu_bad_life = json!({
            "op": "destroy_all",
            "source": "$source",
            "set": {
                "controller_relation": "any",
                "target_controller": null,
                "exclude_source": false,
                "query": { "zones": ["battlefield"] }
            },
            "followup": {
                "schema_version": 1,
                "scope": {
                    "controller_relation": "any",
                    "target_controller": null,
                    "exclude_source": false,
                    "query": { "zones": ["battlefield"] }
                },
                "effect": { "op": "life", "delta": -1, "player": "$controller" },
            },
        });
        assert!(lower_destroy_all(&ctx, as_map(&da_fu_bad_life), &[], &mut derivs).is_err());

        for (sv, kind, expected) in [
            (3, "destroyed_permanent_black_green_allocation", DestroyAllFollowup::CullingRitualMana),
            (6, "affected_artifact_controller_mana_value_life", DestroyAllFollowup::SeedsOfInnocenceLife),
            (8, "destroyed_creatures_controller_life_loss", DestroyAllFollowup::DeadlyTempestLifeLoss),
            (9, "return_committed_black_zombie_exile_spell", DestroyAllFollowup::NecromanticSelectionReturn),
        ] {
            let node = json!({
                "op": "destroy_all",
                "source": "$source",
                "set": {
                    "controller_relation": "any",
                    "target_controller": null,
                    "exclude_source": false,
                    "query": { "zones": ["battlefield"] }
                },
                "followup": {
                    "schema_version": sv,
                    "scope": {
                        "controller_relation": "any",
                        "target_controller": null,
                        "exclude_source": false,
                        "query": { "zones": ["battlefield"] }
                    },
                    "effect": { "kind": kind },
                },
            });
            match lower_destroy_all(&ctx, as_map(&node), &[], &mut derivs).unwrap() {
                Operation::DestroyAllWithFollowup { followup, .. } => assert_eq!(followup, expected),
                other => panic!("expected DestroyAllWithFollowup, got {other:?}"),
            }
        }

        // w8_power_damage_ext::parse_public_zone_battlefield_set_v6: sv=78 and sv=3 fail closed cleanly
        let sv78 = json!({
            "op": "move_public_zone_set",
            "source": "$source",
            "set": {
                "schema_version": 78,
                "origin": "graveyard",
                "destination": "battlefield",
                "relation_axis": "owner",
                "seat_relation": "any",
                "target_seat": null,
                "exclude_source": false,
                "battlefield_controller": "owner",
                "battlefield_tapped": false,
                "cast_spell_names": "$context.cast_name_graveyard_return",
                "query": {},
            },
        });
        let err_sv78 =
            lower_move_public_zone_set(&ctx, as_map(&sv78), &[], &mut derivs).unwrap_err();
        assert!(err_sv78.message.contains("cast_spell_names"));

        let sv3 = json!({
            "op": "move_public_zone_set",
            "source": "$source",
            "set": {
                "schema_version": 3,
                "origin": "graveyard",
                "destination": "battlefield",
                "relation_axis": "owner",
                "seat_relation": "actor",
                "target_seat": null,
                "exclude_source": false,
                "battlefield_controller": "owner",
                "battlefield_tapped": false,
                "query": {},
            },
        });
        assert!(matches!(
            lower_move_public_zone_set(&ctx, as_map(&sv3), &[], &mut derivs).unwrap(),
            Operation::MovePublicZoneSet {
                selection: PublicZoneSelection::Filtered {
                    origin: Zone::Graveyard,
                    destination: Zone::Battlefield,
                    axis: PublicZoneRelationAxis::Owner,
                    scope: PublicZoneSeatScope::Actor,
                    exclude_source: false,
                    battlefield_controller: None,
                    battlefield_tapped: false,
                    ..
                },
            }
        ));

        let sv3_actor_tapped = json!({
            "op": "move_public_zone_set",
            "source": "$source",
            "set": {
                "schema_version": 3,
                "origin": "graveyard",
                "destination": "battlefield",
                "relation_axis": "owner",
                "seat_relation": "any",
                "target_seat": null,
                "exclude_source": false,
                "battlefield_controller": "actor",
                "battlefield_tapped": true,
                "query": { "zones": ["graveyard"], "types_all": ["creature"] },
            },
        });
        assert!(matches!(
            lower_move_public_zone_set(&ctx, as_map(&sv3_actor_tapped), &[], &mut derivs).unwrap(),
            Operation::MovePublicZoneSet {
                selection: PublicZoneSelection::Filtered {
                    origin: Zone::Graveyard,
                    destination: Zone::Battlefield,
                    axis: PublicZoneRelationAxis::Owner,
                    scope: PublicZoneSeatScope::Any,
                    exclude_source: false,
                    battlefield_controller: Some(RecipientRef::Controller),
                    battlefield_tapped: true,
                    ..
                },
            }
        ));

        let sv3_bad_origin = json!({
            "op": "move_public_zone_set",
            "source": "$source",
            "set": {
                "schema_version": 3,
                "origin": "battlefield",
                "destination": "battlefield",
                "relation_axis": "controller",
                "seat_relation": "actor",
                "target_seat": null,
                "exclude_source": false,
                "battlefield_controller": "owner",
                "battlefield_tapped": false,
                "query": { "zones": ["battlefield"] },
            },
        });
        assert!(lower_move_public_zone_set(&ctx, as_map(&sv3_bad_origin), &[], &mut derivs).is_err());

        let sv3_bad_ctrl = json!({
            "op": "move_public_zone_set",
            "source": "$source",
            "set": {
                "schema_version": 3,
                "origin": "graveyard",
                "destination": "battlefield",
                "relation_axis": "owner",
                "seat_relation": "actor",
                "target_seat": null,
                "exclude_source": false,
                "battlefield_controller": "opponents",
                "battlefield_tapped": false,
                "query": {},
            },
        });
        assert!(lower_move_public_zone_set(&ctx, as_map(&sv3_bad_ctrl), &[], &mut derivs).is_err());
    }

}
