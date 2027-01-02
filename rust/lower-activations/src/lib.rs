//! Lower source-bound activated abilities and selected activation object costs.
//!
//! Faithfully ports `scripts/native_pack/activated_actions.py` and
//! `scripts/native_pack/activation_extensions.py` directly onto
//! `np_card_program::artifacts::*` with zero mirror structs.

#![forbid(unsafe_code)]
#![recursion_limit = "256"]

#[allow(unused_imports)]
use np_card_program::OperationValidateExt;
pub use np_lower_activations_mana::catalog;
pub use np_lower_activations_mana::draw_prices;
pub mod channel;
pub use np_lower_activations_mana::equipment;
pub use equipment::validate_token_equip_child;
pub mod granted;
pub use np_lower_activations_mana::temporary_mana;
pub use np_lower_activations_mana::temporary_bounce;
pub mod keywords;
pub use np_lower_activations_mana::mana;
pub use np_lower_activations_mana::mana_potential;
pub use np_lower_activations_mana::pricing;
pub use np_lower_activations_mana::requirements;
pub use np_lower_activations_mana::selected_costs;
pub mod zone_returns;

use np_card_program::artifacts::ManaCost;
use serde_json::{Map, Value, json};
use np_lowering_input::context::{LoweringContext, LoweringError, LoweringResult, exact_bool, exact_str, exact_u32, is_version_one};
use np_lowering_input::input::AbilityIR;

/// Focused callbacks for unextracted `np-lowering` helpers used during
/// activation lowering and Equip/Reconfigure payload construction.
pub struct ActivationHooks<'a> {
    pub lower_targets:
        &'a dyn Fn(&LoweringContext<'_>, &Value) -> LoweringResult<Vec<TargetRequirement>>,
    pub bind_public_state_color_activation:
        &'a dyn Fn(&LoweringContext<'_>, &AbilityIR, &mut ActivationSpec) -> LoweringResult<()>,
    pub implicit_counter_kind_increment_target:
        &'a dyn Fn(&LoweringContext<'_>, &AbilityIR) -> bool,
    pub printed_paid_library_lookup:
        &'a dyn Fn(&LoweringContext<'_>, &AbilityIR) -> bool,
    pub printed_token_or_planeswalker_damage:
        &'a dyn Fn(&LoweringContext<'_>, &AbilityIR) -> bool,
    pub implicit_blocker_filter_target:
        &'a dyn Fn(&LoweringContext<'_>, &AbilityIR) -> bool,
    pub implicit_tap_or_control_target:
        &'a dyn Fn(&LoweringContext<'_>, &AbilityIR) -> bool,
    pub implicit_combat_damage_target:
        &'a dyn Fn(&LoweringContext<'_>, &AbilityIR) -> Option<TargetRequirement>,
    pub self_prevention_suspension_price:
        &'a dyn Fn(&LoweringContext<'_>, &AbilityIR) -> Option<u16>,
}

#[cfg(test)]
pub(crate) fn noop_hooks() -> ActivationHooks<'static> {
    fn no_targets(
        _ctx: &LoweringContext<'_>,
        _schema: &Value,
    ) -> LoweringResult<Vec<TargetRequirement>> {
        Err(LoweringError::native("lower_targets hook not wired in unit test"))
    }
    fn no_color(
        _ctx: &LoweringContext<'_>,
        _ability: &AbilityIR,
        _activation: &mut ActivationSpec,
    ) -> LoweringResult<()> {
        Ok(())
    }
    fn no_bool(_ctx: &LoweringContext<'_>, _ability: &AbilityIR) -> bool {
        false
    }
    fn no_target(_ctx: &LoweringContext<'_>, _ability: &AbilityIR) -> Option<TargetRequirement> {
        None
    }
    fn no_price(_ctx: &LoweringContext<'_>, _ability: &AbilityIR) -> Option<u16> {
        None
    }
    ActivationHooks {
        lower_targets: &no_targets,
        bind_public_state_color_activation: &no_color,
        implicit_counter_kind_increment_target: &no_bool,
        printed_paid_library_lookup: &no_bool,
        printed_token_or_planeswalker_damage: &no_bool,
        implicit_blocker_filter_target: &no_bool,
        implicit_tap_or_control_target: &no_bool,
        implicit_combat_damage_target: &no_target,
        self_prevention_suspension_price: &no_price,
    }
}
use np_card_program::artifacts::activation::{ActivationAccess, ActivationCost, ActivationResult, ActivationSpec, ActivationTiming, ManaColorDomain, ManaOutput, ManaSpendRestriction};
use np_card_program::artifacts::activation_requirements::{ActivationRequirements, ActivationUseLimit, AttachmentActivation};
use np_card_program::artifacts::cost::{CostSpec, validate_priced_mana_input};
use np_card_program::artifacts::{AbilityKind, ManaColor, Operation, TargetRequirement};

pub fn lower_boast_permission(
    ctx: &LoweringContext<'_>, ability: &AbilityIR,
) -> LoweringResult<Option<AbilityKind>> {
    let id = "permission.activation.boast-twice.v1";
    if !ability.handlers.iter().any(|handler| handler_id(handler) == Some(id)) {
        return Ok(None);
    }
    if ctx.schema_version < 6 || ability.event != "activation.permission"
        || ability.active_zone != "battlefield"
        || !ability.has_capability("activation.boast.controlled_twice_on_your_turn")
        || ability.handlers != [json!({"event":"activation.permission","handler_id":id,"schema_version":1})]
        || !ability.effects.is_empty() || !ability.modes.is_empty() || ability.cost_schema.is_some()
        || ability.target_schema.is_some() || ability.event_condition.is_some()
        || ability.destination.is_some() || ability.trigger_limit.is_some()
    {
        return Err(LoweringError::native("Boast permission requires its exact controlled-creature envelope"));
    }
    Ok(Some(AbilityKind::AllowControlledCreatureBoastTwice))
}

pub fn lower_fixed_activation_ban(
    spec: &ActivationBanSpec,
) -> LoweringResult<np_card_program::artifacts::AbilityKind> {
    use np_card_program::artifacts::{
        AbilityKind, AttachedActivationScope, BattlefieldActivationBanScope, CardType,
        PlayerActivationBanScope,
    };
    if spec.controller_relation == ActivationBanControllerRelation::Any
        && !spec.prevents_untap && spec.predicate_types_any.is_empty()
        && spec.predicate_zones.is_empty()
    {
        let scope = match (spec.subject_relation, spec.scope, spec.player_restriction) {
            (ActivationBanSubjectRelation::Actor, ActivationBanScope::All,
                Some(ActivationBanPlayerRestriction::ActorOtherTurn)) =>
                Some(PlayerActivationBanScope::DuringOtherPlayersTurn),
            (ActivationBanSubjectRelation::CyclingPlayers, ActivationBanScope::Cycling, None) =>
                Some(PlayerActivationBanScope::Cycling),
            _ => None,
        };
        if let Some(scope) = scope {
            return Ok(AbilityKind::PlayerActivationBan { scope });
        }
    }
    if spec.scope == ActivationBanScope::All
        && spec.controller_relation == ActivationBanControllerRelation::Any
        && spec.player_restriction.is_none()
    {
        match spec.subject_relation {
            ActivationBanSubjectRelation::Query if !spec.prevents_untap
                && spec.predicate_types_any == ["artifact"]
                && spec.predicate_zones == ["battlefield"] =>
            {
                return Ok(AbilityKind::ProhibitArtifactActivations);
            }
            ActivationBanSubjectRelation::EnchantedObject
                if spec.predicate_types_any.is_empty() && spec.predicate_zones.is_empty() =>
            {
                return Ok(AbilityKind::AttachedActivationRule { scope: AttachedActivationScope::All });
            }
            _ => {}
        }
    }
    if spec.subject_relation == ActivationBanSubjectRelation::Query
        && !spec.prevents_untap
        && spec.player_restriction.is_none()
        && spec.predicate_zones == ["battlefield"]
    {
        let mut types_any = spec.predicate_types_any.iter().map(|ty| match ty.as_str() {
            "artifact" => Ok(CardType::Artifact),
            "creature" => Ok(CardType::Creature),
            "planeswalker" => Ok(CardType::Planeswalker),
            _ => Err(LoweringError::native("unsupported battlefield activation ban source type")),
        }).collect::<LoweringResult<Vec<_>>>()?;
        types_any.sort_unstable();
        let opponents_only = spec.controller_relation == ActivationBanControllerRelation::SourceOpponents;
        let scope = match spec.scope {
            ActivationBanScope::All => BattlefieldActivationBanScope::All,
            ActivationBanScope::Nonmana => BattlefieldActivationBanScope::Nonmana,
            ActivationBanScope::Loyalty
                if types_any == [CardType::Planeswalker] && !opponents_only =>
                    BattlefieldActivationBanScope::Loyalty,
            _ => return Err(LoweringError::native("unsupported activation.permission query scope")),
        };
        if !types_any.is_empty() && types_any.windows(2).all(|pair| pair[0] < pair[1]) {
            return Ok(AbilityKind::BattlefieldActivationBan { types_any, scope, opponents_only });
        }
    }
    Err(LoweringError::native("unsupported activation.permission subject or scope"))
}

pub use self::catalog::{
    ActivationBanControllerRelation, ActivationBanPlayerRestriction, ActivationBanScope,
    ActivationBanSpec, ActivationBanSubjectRelation, parse_activation_permission_rule,
};
use self::catalog::{ActivationFlags, CATALOG, CHOSEN_COLOR, CREW, FIXED_COUNTER_KEYWORD, FIXED_RESULT, GRANTED_EQUIP_CAPABILITIES, PUBLIC_QUANTITY, RECONFIGURE_CAPABILITY, SELF_ZONE_MOVE, SourceMeta, base_cost, catalog_envelope, catalog_matches, describe_unported_catalog_field, expected_cost_schema, handler_id, is_valid_public_activation_marker, mana_cost_to_json, mana_is_nonzero, parse_catalog_context, parse_handler_envelope, partition_handlers, stack_activation_for_version, zero_mana};
use self::equipment::{canonical_equip, equip_planeswalker_target_schema, equip_target_schema, granted_equip_activation, is_verified_equip_builtin_key, reconfigure_activation, reconfigure_target_schema, reconfigure_unattach_condition, verified_restricted_equip_target_schema};
use self::granted::{is_catalogless_granted_battlefield_activation, lower_catalogless_granted_with_choices, lower_compact_granted_choices};
use self::keywords::{crew_activation, level_up_activation, try_non_battlefield_access};
use self::mana::{SELECTED_COST_V3, STORAGE_SPLIT, has_mana_spend_restriction_proof, is_skip_actor_untap_fixed_result, is_storage_split_mana_entry, lower_mana_result, lower_storage_split_mana, parse_chosen_color_spend_restriction, parse_mana_spend_restriction, public_quantity_mana, skip_actor_untap_result, source_chosen_color};
use self::mana_potential::{LAND_PLAY_OUTPUT, LAND_POTENTIAL, lower_land_play_mana, lower_land_potential_mana};
use self::pricing::{compact_cost_schema_matches, is_verified_gain_life_builtin_key, price_options};
use self::requirements::{activation_limit_value, checked_boast_descriptor, checked_life_payment, checked_power_up_descriptor, lower_activation_conditions, lower_legendary_creature_reduction, lower_local_mana_adjustment, loyalty_activation, push_activation_limit, source_counter_cost};
use self::selected_costs::{basic_land_subtype_pair, is_fixed_basic_land_search, is_mana_tap_or_sacrifice_supplemental, is_station_object_cost, selected_object_payment};
use self::zone_returns::{is_aura_self_bounce_return, own_graveyard_return, parse_pending_announced_x_activation_cost, parse_pending_energy_activation_cost};

fn verified_public_timing(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    marker: &Value,
    flags: ActivationFlags,
    meta: &SourceMeta,
) -> Option<ActivationTiming> {
    if ctx.schema_version < 6 || flags.mana_ability || ability.active_zone != "battlefield"
        || !ability.has_capability("activation.permission.public_battlefield")
    {
        return None;
    }
    let map = marker.as_object()?;
    if map.len() != 2 {
        return None;
    }
    let (timing, clause) = match (
        map.get("schema_version")?.as_u64()?,
        map.get("timing")?.as_str()?,
        flags.sorcery_speed,
    ) {
        (2, "any_upkeep", false) =>
            (ActivationTiming::AnyUpkeep, "Any player may activate this ability but only during any upkeep step."),
        (2, "activators_draw_step", false) =>
            (ActivationTiming::ActivatorsDrawStep, "Any player may activate this ability but only during their draw step."),
        (3, "opponents_sorcery", true) =>
            (ActivationTiming::SourceOpponentsSorcery, "Only your opponents may activate this ability and only as a sorcery."),
        _ => return None,
    };
    if timing != ActivationTiming::SourceOpponentsSorcery
        && !ability.has_capability("activation.permission.public_step_window")
    {
        return None;
    }
    let oracle = ctx.face.map_or(ctx.record.oracle_text.as_str(), |face| face.oracle_text.as_str());
    let line = oracle.lines().nth(usize::try_from(meta.line_index).ok()?)?;
    let (prefix, actual_clause) = line.trim().rsplit_once(". ")?;
    if actual_clause != clause {
        return None;
    }
    let catalog_line = format!("{prefix}.");
    let catalog_sorcery_line = format!("{catalog_line} Activate only as a sorcery.");
    (meta.oracle_line == catalog_line
        || (timing == ActivationTiming::SourceOpponentsSorcery
            && meta.oracle_line == catalog_sorcery_line))
        .then_some(timing)
}

pub fn is_public_power_double_body(effects: &[Value]) -> bool {
    effects == [json!({
        "op": "apply_source_characteristics_until_end_of_turn", "schema_version": 19,
        "card": "$source.zone_object", "stat": "power", "factor": 2,
    })]
}

fn verified_public_power_double(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    marker: &Value,
    flags: ActivationFlags,
    meta: &SourceMeta,
) -> bool {
    if ctx.schema_version < 6 || flags.mana_ability || flags.sorcery_speed
        || ability.active_zone != "battlefield" || ability.target_schema.is_some()
        || !ability.has_capability("activation.permission.public_battlefield")
        || !is_valid_public_activation_marker(marker, false)
        || !is_public_power_double_body(&ability.effects)
    {
        return false;
    }
    let printed = ctx.face.map_or(ctx.record.oracle_text.as_str(), |face| face.oracle_text.as_str());
    let Some(line) = printed.lines().nth(meta.line_index as usize) else { return false; };
    let name = ctx.face.map_or(ctx.record.name.as_str(), |face| face.name.as_str());
    let short = name.split_once(", ").map_or(name, |(short, _)| short);
    let exact_effect = |source| format!("Double {source}'s power until end of turn.");
    (meta.effect_text == exact_effect(name) || meta.effect_text == exact_effect(short)
        || meta.effect_text == exact_effect("this creature"))
        && line.trim().strip_suffix(" Any player may activate this ability.")
            == Some(meta.oracle_line.as_str())
}

fn parse_wave5a_public_activation_timing(
    value: &Value,
    schema_version: u16,
    flags: ActivationFlags,
) -> Option<ActivationTiming> {
    if schema_version < 6 || flags.mana_ability {
        return None;
    }
    let map = value.as_object()?;
    if map.len() != 2 || !is_version_one(map.get("schema_version").unwrap_or(&Value::Null)) {
        return None;
    }
    match map.get("timing").and_then(Value::as_str)? {
        "any_upkeep" if !flags.sorcery_speed => Some(ActivationTiming::AnyUpkeep),
        "activators_draw_step" if !flags.sorcery_speed => {
            Some(ActivationTiming::ActivatorsDrawStep)
        }
        "opponents_sorcery" if flags.sorcery_speed => Some(ActivationTiming::OpponentsSorcery),
        _ => None,
    }
}

/// Lower static activation mana cost modifiers (`activation.mana_cost.modify`).
pub fn lower_activation_cost_modifier(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
) -> LoweringResult<Option<AbilityKind>> {
    mana::lower_activation_cost_modifier(ctx, ability)
}

/// Emit the legacy fixed tap-for-one carrier for an intrinsic mana color.
pub fn fixed_one_mana(color: ManaColor) -> AbilityKind {
    let mut bundle = [0u32; 6];
    bundle[color.index()] = 1;
    AbilityKind::Activated {
        activation: ActivationSpec {
            access: ActivationAccess::BattlefieldController,
            timing: ActivationTiming::Priority,
            cost: base_cost(zero_mana(), true, false),
            result: ActivationResult::Mana(ManaOutput::FixedBundle(bundle)),
            spend_restriction: None,
            requirements: ActivationRequirements::default(),
        },
    }
}

/// Lower selected object activation costs (sacrifice/discard/exile/tap) for a schema-v5+ activation.
pub fn lower_object_costs(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
) -> LoweringResult<Option<CostSpec>> {
    if ctx.schema_version < 5 || ability.event != "activate" {
        return Ok(None);
    }
    if is_catalogless_granted_battlefield_activation(ctx, ability) {
        let cost_map = ability
            .cost_schema
            .as_ref()
            .and_then(Value::as_object)
            .ok_or_else(|| {
                LoweringError::native(
                    "catalogless granted activation requires a typed cost_schema object",
                )
            })?;
        return lower_compact_granted_choices(ability, cost_map, ctx.schema_version);
    }
    let catalogs: Vec<&Map<String, Value>> = ability
        .handlers
        .iter()
        .filter(|h| handler_id(h) == Some(CATALOG))
        .filter_map(|h| h.get("ability").and_then(Value::as_object))
        .collect();
    if catalogs.len() != 1 {
        return Err(LoweringError::native(
            "selected activation costs require the unique pinned catalog",
        ));
    }
    let selected = selected_object_payment(ctx, ability, catalogs[0], &np_lower_combat_rules::max_speed::bind_activation)?;
    if let Some(field) = catalogs[0].get("loyalty_x") {
        if ctx.schema_version < 6 || field != &Value::Bool(true)
            || !has_loyalty_x(ability) || selected.is_some()
            || catalogs[0].get("loyalty_delta") != Some(&json!(0))
            || catalogs[0].get("announced_x_symbols").is_some_and(|v| !v.is_null())
            || parse_random_discard_payment(ctx, ability, catalogs[0])? > 0
        {
            return Err(LoweringError::native("invalid announced loyalty payment"));
        }
        return Ok(Some(CostSpec { loyalty_x: true, ..CostSpec::default() }));
    }
    let selected = if catalogs[0].get("announced_x_symbols").is_some_and(|v| !v.is_null()) {
        Some(announced_x_payment(ctx, ability, catalogs[0], selected)?)
    } else {
        selected
    };
    let random_discard = parse_random_discard_payment(ctx, ability, catalogs[0])?;
    if random_discard > 0 {
        if selected.is_some()
            || catalogs[0].get("zones") != Some(&json!(["battlefield"]))
            || catalogs[0].get("mana_ability") == Some(&json!(true))
            || catalogs[0].get("sorcery_speed") == Some(&json!(true))
        {
            return Err(LoweringError::native(
                "random_discard_payment requires a battlefield stack activation without conflicting sibling costs",
            ));
        }
        let cost_spec = CostSpec {
            random_discard,
            ..Default::default()
        };
        cost_spec
            .validate_for_activation()
            .map_err(|err| LoweringError::native(err.to_string()))?;
        return Ok(Some(cost_spec));
    }
    Ok(selected)
}

pub fn has_loyalty_x(ability: &AbilityIR) -> bool {
    ability.event == "activate" && ability.active_zone == "battlefield"
        && ability.has_capability("activation.loyalty.announced_x")
        && ability.has_capability("quantity_expression.declared_effect_amount")
        && ability.effects.len() == 1 && ability.modes.is_empty()
        && ability.cost_schema.as_ref().is_some_and(|cost| {
            cost.get("loyalty_x") == Some(&Value::Bool(true))
                && cost.get("loyalty_delta") == Some(&json!(0))
                && matches!(cost.get("text").and_then(Value::as_str), Some("−X" | "-X" | "âˆ’X"))
        })
}

pub fn is_variable_reinforce(ability: &AbilityIR) -> bool {
    ability.event == "activate" && ability.active_zone == "hand"
        && [
            "activation.mana_cost.announced_x",
            "activation.mana_cost.announced_x_source_discard",
            "activation.source_zone_change.fixed",
            "quantity_expression.declared_effect_amount",
            "counter.producer.fixed_effect", "target.revalidate_resolution",
        ].iter().all(|cap| ability.has_capability(cap))
        && ability.target_schema.as_ref() == Some(&json!({
            "categories":["permanent"],"count":1,"types_any":["creature"],"zones":["battlefield"]
        }))
        && ability.effects == [json!({
            "op":"place_counters","source":"$source","counter":"+1/+1","card":"$target.0",
            "amount":{"kind":"cast_x_effect_amount","schema_version":1,"coefficient":1}
        })]
        && ability.cost_schema.as_ref().is_some_and(|cost|
            cost["announced_x_symbols"].as_u64() == Some(1)
                && cost["discard_source"].as_bool() == Some(true))
}

fn verified_variable_channel(ability: &AbilityIR, raw: &Map<String, Value>) -> bool {
    if ability.active_zone != "hand"
        || ![
            "activation.mana_cost.announced_x",
            "activation.mana_cost.announced_x_source_discard",
            "activation.source_zone_change.fixed",
            "quantity_expression.declared_effect_amount",
        ].into_iter().all(|capability| ability.has_capability(capability))
    {
        return false;
    }
    let Some(cost_text) = raw.get("cost_text").and_then(Value::as_str) else {
        return false;
    };
    let Some(mana_text) = cost_text.strip_suffix(", Discard this card") else {
        return false;
    };
    let Some(cost_schema) = &ability.cost_schema else {
        return false;
    };
    let Ok((printed_mana, symbols)) =
        np_lower_costs::costs::parse_printed_mana_cost(Some(mana_text))
    else {
        return false;
    };
    cost_schema.get("text").and_then(Value::as_str) == Some(cost_text)
        && raw.get("mana") == Some(&mana_cost_to_json(printed_mana))
        && cost_schema.get("mana") == raw.get("mana")
        && symbols == ["X"]
        && raw.get("announced_x_symbols") == Some(&json!(1))
        && raw.get("oracle_line").and_then(Value::as_str)
            .is_some_and(|line| line.starts_with(&format!("Channel — {cost_text}: ")))
        && raw.get("sorcery_speed") == Some(&Value::Bool(false))
        && raw.get("tap_source") == Some(&Value::Bool(false))
        && raw.get("sacrifice_source") == Some(&Value::Bool(false))
        && raw.get("mana_ability") == Some(&Value::Bool(false))
}

pub fn verified_hand_channel_x(ctx: &LoweringContext<'_>) -> LoweringResult<bool> {
    let Some(ability) = ctx.current_ability else { return Ok(false); };
    if ctx.schema_version < 6 || ability.event != "activate" || ability.active_zone != "hand"
        || ability.handlers.len() != 1 || !ability.modes.is_empty()
    {
        return Ok(false);
    }
    let Some(raw) = ability.handlers[0].get("ability").and_then(Value::as_object) else {
        return Ok(false);
    };
    if !verified_variable_channel(ability, raw) {
        return Ok(false);
    }
    Ok(matches!(try_non_battlefield_access(ctx, ability)?,
        Some(AbilityKind::Activated { activation })
            if activation.access == ActivationAccess::HandOwner
                && activation.cost.discard_source
                && activation.result == ActivationResult::Stack)
        && lower_object_costs(ctx, ability)?.is_some_and(|cost| cost.x_units == 1))
}

pub fn announced_x_payment(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    raw: &Map<String, Value>,
    supplemental: Option<CostSpec>,
) -> LoweringResult<CostSpec> {
    let x_spec = parse_pending_announced_x_activation_cost(ctx, ability)?;
    if raw.get("announced_x_symbols") != Some(&json!(x_spec.announced_x_symbols))
        || x_spec.announced_x_symbols == 0
        || x_spec.untap_source
        || (x_spec.discard_source && !(ctx.schema_version >= 6
            && (is_variable_reinforce(ability) || verified_variable_channel(ability, raw))
            && raw.get("discard_source") == Some(&Value::Bool(true))
            && raw.get("zones") == Some(&json!(["hand"]))
            && x_spec.announced_x_minimum.is_none()
            && x_spec.choices.is_empty() && supplemental.is_none()))
        || x_spec.energy_payment > 0
        || x_spec.source_counter_removal_cost.is_some()
        || (!x_spec.choices.is_empty() && supplemental.is_none())
    {
        return Err(LoweringError::native(
            "announced_x_symbols activation carries an unported sibling cost or minimum",
        ));
    }
    if let Some(min_x) = x_spec.announced_x_minimum {
        if raw.get("announced_x_minimum") != Some(&json!(min_x)) {
            return Err(LoweringError::native(
                "announced_x_minimum activation differs from its validated cost_schema",
            ));
        }
    } else if raw.get("announced_x_minimum").is_some_and(|v| !v.is_null()) {
        return Err(LoweringError::native(
            "announced_x_minimum activation differs from its validated cost_schema",
        ));
    }
    let mut cost_spec = supplemental.unwrap_or_default();
    cost_spec.x_units = x_spec.announced_x_symbols;
    cost_spec.x_min = x_spec.announced_x_minimum.unwrap_or(0);
    cost_spec
        .validate_for_activation()
        .map_err(|err| LoweringError::native(err.to_string()))?;
    Ok(cost_spec)
}

fn parse_random_discard_payment(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    raw: &Map<String, Value>,
) -> LoweringResult<u16> {
    let Some(value) = raw.get("random_discard_payment").filter(|v| !v.is_null()) else {
        return Ok(0);
    };
    let count_u64 = value.as_u64().ok_or_else(|| {
        LoweringError::native("random_discard_payment must be a nonnegative integer")
    })?;
    if count_u64 == 0 {
        return Ok(0);
    }
    if ctx.schema_version < 6 {
        return Err(LoweringError::native(
            "random_discard_payment requires schema-v6",
        ));
    }
    let count = u16::try_from(count_u64).map_err(|_| {
        LoweringError::native("random_discard_payment exceeds u16 range")
    })?;
    let schema_val = ability
        .cost_schema
        .as_ref()
        .and_then(|schema| schema.get("random_discard_payment"))
        .filter(|v| !v.is_null())
        .ok_or_else(|| {
            LoweringError::native(
                "random_discard_payment requires matching cost_schema declaration",
            )
        })?;
    if schema_val.as_u64() != Some(count_u64) {
        return Err(LoweringError::native(
            "random_discard_payment differs from its declared cost_schema",
        ));
    }
    Ok(count)
}

/// Verify a bounded fixed owned-hand discard alongside an ordinary paid X.
pub fn verified_fixed_discard_x(
    ctx: &LoweringContext<'_>,
    count: u16,
    color: np_card_program::artifacts::ManaColor,
    hooks: &ActivationHooks<'_>,
) -> LoweringResult<bool> {
    use np_card_program::artifacts::{ManaCost, ObjectPredicate};
    use np_card_program::artifacts::cost::ObjectCost;
    use np_card_program::artifacts::selected_cost::{PayerAccess, SelectedOperation, SourceRelation};
    use np_game_types::object::Zone;
    let Some(ability) = ctx.current_ability else { return Ok(false); };
    if ctx.schema_version != 6 || ability.event != "activate" || ability.active_zone != "battlefield"
        || ctx.current_mode.is_some() || ctx.has_instruction_children()
        || !["activation.mana_cost.announced_x", "activation.mana_cost.announced_x_fixed_discard",
            "activation.selected_zone_change.fixed", "quantity_expression.declared_effect_amount"]
            .into_iter().all(|capability| ctx.has_capability(capability))
    {
        return Ok(false);
    }
    let mut expected_mana = [0; 6];
    expected_mana[color.index()] = 1;
    let Some(AbilityKind::Activated { activation }) = lower_activation(ctx, ability, hooks)? else { return Ok(false); };
    if activation.access != ActivationAccess::BattlefieldController
        || activation.result != ActivationResult::Stack || activation.timing != ActivationTiming::Priority
        || !activation.requirements.is_empty() || activation.spend_restriction.is_some()
        || activation.cost != base_cost(ManaCost { generic: 0, colored: expected_mana }, true, false)
    {
        return Ok(false);
    }
    let Some(supplemental) = lower_object_costs(ctx, ability)? else { return Ok(false); };
    Ok(matches!(supplemental.objects.as_slice(), [ObjectCost::Selected { term }]
        if term.operation == SelectedOperation::Discard && term.access == PayerAccess::OwnHand
            && term.source_relation == SourceRelation::Eligible && term.count == count
            && term.predicate.as_ref().is_none_or(|predicate| predicate == &ObjectPredicate {
                zones: vec![Zone::Hand], ..Default::default()
            })
            && supplemental == CostSpec {x_units: 1, objects: supplemental.objects.clone(), ..Default::default() }))
}

/// Lower a checked activation into `artifacts::AbilityKind::Activated`.
/// Recover exact executable operands for a legacy producer whose duplicated
/// action fields were omitted. The normal activation catalog still signs price.
pub fn matches_printed_legacy_activation(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    node: &Value,
    capability: &str,
) -> bool {
    ctx.schema_version == 6 && ctx.is_current_face(ability)
        && ability.event == "activate" && ability.active_zone == "battlefield"
        && ability.target_schema.is_none() && ability.modes.is_empty()
        && ability.trust_level == "trusted" && !ability.requires_arbiter
        && ability.has_capability(capability)
        && ability.effects.as_slice() == std::slice::from_ref(node)
}

pub fn printed_activation_line<'a>(
    ctx: &LoweringContext<'a>,
    ability: &AbilityIR,
) -> Option<&'a str> {
    ctx.face?.oracle_text.lines().nth(usize::try_from(ability.source_line()?.checked_sub(1)?).ok()?)
}

pub fn lower_activation(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    hooks: &ActivationHooks<'_>,
) -> LoweringResult<Option<AbilityKind>> {
    if ability.event != "activate" {
        return Ok(None);
    }
    if let Some(non_bf) = try_non_battlefield_access(ctx, ability)? {
        return Ok(Some(non_bf));
    }
    let graveyard = ctx.schema_version >= 5 && ability.active_zone == "graveyard";
    if (!graveyard && ability.active_zone != "battlefield")
        || ability.destination.is_some()
        || ability.trigger_limit.is_some()
        || ability.event_condition.is_some()
    {
        return Err(LoweringError::native(
            "activation requires the ordinary battlefield window",
        ));
    }

    let (catalogs, authorities) = partition_handlers(ability);

    // Standalone Crew ability without pinned catalog wrapper.
    if catalogs.is_empty()
        && ctx.schema_version >= 6
        && authorities.len() == 1
        && handler_id(authorities[0]) == Some(CREW)
    {
        let spec = parse_handler_envelope(authorities[0], CREW, 1, None, "Crew activation")?;
        let meta = SourceMeta {
            ability_id: exact_str(spec.get("ability_id").unwrap_or(&Value::Null), "ability_id")?
                .to_string(),
            line_index: exact_u32(spec.get("line_index").unwrap_or(&Value::Null), "line_index")?,
            oracle_line: exact_str(
                spec.get("oracle_line").unwrap_or(&Value::Null),
                "oracle_line",
            )?
            .to_string(),
            cost_text: String::new(),
            effect_text: String::new(),
        };
        let mut synthetic_raw = Map::new();
        synthetic_raw.insert(
            "crew_threshold".into(),
            spec.get("threshold").cloned().unwrap_or(Value::Null),
        );
        synthetic_raw.insert("tap_source".into(), json!(false));
        synthetic_raw.insert("sacrifice_source".into(), json!(false));
        synthetic_raw.insert("mana_ability".into(), json!(false));
        synthetic_raw.insert("sorcery_speed".into(), json!(false));
        synthetic_raw.insert("life_payment".into(), json!(0));
        synthetic_raw.insert("loyalty_delta".into(), Value::Null);
        synthetic_raw.insert("target_schema".into(), Value::Null);
        let (threshold, requirements) = crew_activation(
            ctx,
            ability,
            &synthetic_raw,
            &meta,
            zero_mana(),
            authorities[0],
        )?;
        return stack_activation_for_version(
            ctx.schema_version,
            ActivationAccess::BattlefieldController,
            ActivationTiming::Priority,
            ActivationCost {
                crew_power: Some(threshold),
                ..base_cost(zero_mana(), false, false)
            },
            requirements,
            None,
        )
        .map(Some);
    }

    if catalogs.is_empty()
        && authorities.is_empty()
        && is_catalogless_granted_battlefield_activation(ctx, ability)
    {
        let cost_map = ability
            .cost_schema
            .as_ref()
            .and_then(Value::as_object)
            .ok_or_else(|| {
                LoweringError::native(
                    "catalogless granted activation requires a typed cost_schema object",
                )
            })?;
        if let Some(supplemental) =
            lower_compact_granted_choices(ability, cost_map, ctx.schema_version)?
        {
            return lower_catalogless_granted_with_choices(ability, cost_map, &supplemental)
                .map(Some);
        }
        let mut lowered = granted::lower_catalogless_granted_activation(ctx, ability)?;
        if let Some(AbilityKind::Activated { activation }) = &mut lowered {
            (hooks.bind_public_state_color_activation)(ctx, ability, activation)?;
        }
        return Ok(lowered);
    }

    if catalogs.len() != 1 {
        return Err(LoweringError::native(
            "activation must have a unique pinned catalog entry",
        ));
    }
    let catalog = catalogs[0];
    let (raw, meta, mana, flags, mut expected) =
        parse_catalog_context(ctx, ability, catalog, "activation")?;
    let mana_json = mana_cost_to_json(mana);

    // Reconfigure pair (schema-v6).
    if ctx.schema_version >= 6 && ability.has_capability(RECONFIGURE_CAPABILITY) {
        let attachment = reconfigure_activation(ctx, ability, raw, &meta, mana)?;
        let mut expected_reconfig = expected;
        if raw.get("reconfigure") == Some(&json!(true)) {
            expected_reconfig.insert("reconfigure".into(), json!(true));
        }
        if attachment == AttachmentActivation::ReconfigureUnattach
            && raw.get("activation_conditions") == Some(&reconfigure_unattach_condition())
        {
            expected_reconfig.insert(
                "activation_conditions".into(),
                reconfigure_unattach_condition(),
            );
        }
        if !authorities.is_empty() || !catalog_matches(catalog, Value::Object(expected_reconfig)) {
            return Err(LoweringError::native(
                "Reconfigure activation catalog retains an unported field or handler",
            ));
        }
        let activation = ActivationSpec {
            access: ActivationAccess::BattlefieldController,
            timing: ActivationTiming::Sorcery,
            cost: base_cost(mana, flags.tap_source, flags.sacrifice_source),
            result: ActivationResult::Stack,
            spend_restriction: None,
            requirements: ActivationRequirements {
                attachment: Some(attachment),
                class_level_equals: None,
                ..ActivationRequirements::default()
            },
        };
        activation.validate(None).map_err(LoweringError::native)?;
        return Ok(Some(AbilityKind::Activated { activation }));
    }

    // Catalog-wrapped Crew activation (schema-v6).
    if ctx.schema_version >= 6 && authorities.len() == 1 && handler_id(authorities[0]) == Some(CREW)
    {
        let (threshold, requirements) =
            crew_activation(ctx, ability, raw, &meta, mana, authorities[0])?;
        expected.insert("crew_threshold".into(), json!(threshold));
        if requirements.limit.is_some() {
            expected.insert(
                "activation_limit".into(),
                raw.get("activation_limit").cloned().unwrap_or(Value::Null),
            );
        }
        if !catalog_matches(catalog, Value::Object(expected)) {
            return Err(LoweringError::native(
                "Crew activation catalog retains an unported field",
            ));
        }
        let activation = ActivationSpec {
            access: ActivationAccess::BattlefieldController,
            timing: ActivationTiming::Priority,
            cost: ActivationCost {
                crew_power: Some(threshold),
                ..base_cost(mana, false, false)
            },
            result: ActivationResult::Stack,
            spend_restriction: None,
            requirements,
        };
        activation.validate(None).map_err(LoweringError::native)?;
        return Ok(Some(AbilityKind::Activated { activation }));
    }

    // Catalog-wrapped Saddle activation (schema-v6, CR 702.171a).
    if authorities.is_empty() && raw.get("saddle_threshold").is_some_and(|v| !v.is_null()) {
        let activation = selected_costs::saddle::lower_saddle_activation(
            ctx, ability, raw, &meta, mana, catalog,
        )?;
        return Ok(Some(AbilityKind::Activated { activation }));
    }

    // Catalog-wrapped Level up activation (schema-v6, `CounterKind::Level`).
    if ctx.schema_version >= 6
        && authorities.len() == 1
        && handler_id(authorities[0]) == Some(FIXED_COUNTER_KEYWORD)
    {
        if !catalog_matches(catalog, Value::Object(expected)) {
            return Err(LoweringError::native(
                "Level up activation catalog retains an unported field",
            ));
        }
        let cost = level_up_activation(ctx, ability, raw, &meta, mana, flags, authorities[0])?;
        return stack_activation_for_version(
            ctx.schema_version,
            ActivationAccess::BattlefieldController,
            ActivationTiming::Sorcery,
            cost,
            ActivationRequirements::default(),
            None,
        )
        .map(Some);
    }

    let exile_source = match raw.get("exile_source") {
        None | Some(Value::Null) => false,
        Some(value) => exact_bool(value, "exile_source")?,
    };
    if exile_source {
        if ctx.schema_version < 6
            || flags.mana_ability
            || flags.sacrifice_source
            || (graveyard && flags.tap_source)
            || raw.get("discard_source") == Some(&json!(true))
            || raw.get("untap_source") == Some(&json!(true))
        {
            return Err(LoweringError::native(
                "exile_source requires a schema-v6 battlefield or graveyard stack ability without sacrifice_source",
            ));
        }
        expected.insert("exile_source".into(), json!(true));
    }

    let untap_source = match raw.get("untap_source") {
        None | Some(Value::Null) => false,
        Some(value) => exact_bool(value, "untap_source")?,
    };
    if untap_source {
        if ctx.schema_version < 6
            || graveyard
            || flags.tap_source
            || flags.mana_ability
            || raw.get("discard_source") == Some(&json!(true))
            || exile_source
        {
            return Err(LoweringError::native(
                "untap_source requires a schema-v6 battlefield stack ability without tap_source, exile_source, or discard_source",
            ));
        }
        expected.insert("untap_source".into(), json!(true));
    }

    let life_payment = checked_life_payment(ctx, ability, raw)?;
    if life_payment > 0 {
        expected.insert("life_payment".into(), json!(life_payment));
    }

    let loyalty_delta = loyalty_activation(ctx, ability, raw, mana)?;
    if let Some(delta) = loyalty_delta {
        expected.insert("loyalty_delta".into(), json!(delta));
    }

    let mut energy_payment: u32 = 0;
    if let Some(raw_energy) = raw.get("energy_payment").filter(|v| !v.is_null()) {
        let raw_energy_amount = exact_u32(raw_energy, "energy_payment")?;
        if raw_energy_amount > 0 {
            if ctx.schema_version < 6 {
                return Err(LoweringError::native(
                    "energy_payment activation requires schema_version >= 6",
                ));
            }
            let spec = parse_pending_energy_activation_cost(ctx, ability)?;
            if u32::from(spec.energy_payment) != raw_energy_amount
                || spec.tap_source != flags.tap_source
                || spec.sacrifice_source != flags.sacrifice_source
                || spec.exile_source != exile_source
                || spec.untap_source != untap_source
                || spec.life_payment != life_payment
            {
                return Err(LoweringError::native(
                    "energy_payment activation differs from its validated cost_schema",
                ));
            }
            energy_payment = u32::from(spec.energy_payment);
            expected.insert("energy_payment".into(), json!(energy_payment));
        }
    }

    let mut access = ActivationAccess::BattlefieldController;
    let mut supplemental: Option<CostSpec> = None;
    let mut announced_x_symbols: u16 = 0;
    let mut announced_x_minimum: Option<u16> = None;
    let mut random_discard: u16 = 0;
    let mut is_boast = false;
    let mut chosen_output: Option<ManaOutput> = None;
    let mut w8_mana_activation: Option<ActivationSpec> = None;
    let mut fixed_mana_aftermath = None;
    let mut requirements = ActivationRequirements::default();
    let mut controlled_step_window = None;

    if ctx.schema_version >= 5 {
        supplemental = selected_object_payment(ctx, ability, raw, &np_lower_combat_rules::max_speed::bind_activation)?;
        if supplemental.is_some() {
            expected.insert("choices".into(), raw["choices"].clone());
        }

        if let Some(raw_options) = raw.get("mana_cost_options").filter(|v| !v.is_null()) {
            let options = price_options(
                ctx,
                ability,
                raw_options,
                raw.get("complex_symbols"),
                mana,
                &meta.cost_text,
                flags.tap_source,
            )?;
            if !options.is_empty() {
                requirements.price_options = options;
                expected.insert("mana_cost_options".into(), raw_options.clone());
                expected.insert(
                    "complex_symbols".into(),
                    raw.get("complex_symbols").cloned().unwrap_or(json!([])),
                );
            }
        }

        if graveyard {
            if exile_source && ctx.schema_version >= 6 {
                if !authorities.is_empty() {
                    return Err(LoweringError::native(
                        "graveyard exile_source activation cannot carry an unported authority handler",
                    ));
                }
                access = ActivationAccess::GraveyardOwner;
                expected.insert("zones".into(), json!(["graveyard"]));
            } else {
                if authorities.len() != 1 {
                    return Err(LoweringError::native(
                        "graveyard activation requires its unique self-return authority",
                    ));
                }
                access = own_graveyard_return(
                    ability,
                    authorities[0],
                    raw,
                    mana,
                    ctx.schema_version,
                    supplemental.is_some(),
                    exile_source,
                    life_payment,
                    !requirements.price_options.is_empty(),
                )?;
                expected.insert("zones".into(), json!(["graveyard"]));
            }
        }

        if !is_storage_split_mana_entry(raw) && let Some(raw_counter) = raw.get("source_counter_removal_cost") {
            if let Some(counter) = source_counter_cost(ctx, ability, raw_counter)? {
                requirements.source_counter = Some(counter);
                expected.insert("source_counter_removal_cost".into(), raw_counter.clone());
            }
        }

        if ctx.schema_version >= 6
            && raw.get("announced_x_symbols").is_some_and(|v| !v.is_null())
        {
            let cost_spec = announced_x_payment(ctx, ability, raw, supplemental)?;
            announced_x_symbols = cost_spec.x_units;
            announced_x_minimum = (cost_spec.x_min > 0).then_some(cost_spec.x_min);
            supplemental = Some(cost_spec);
            expected.insert(
                "announced_x_symbols".into(),
                raw["announced_x_symbols"].clone(),
            );
            if let Some(min_x) = announced_x_minimum {
                expected.insert("announced_x_minimum".into(), json!(min_x));
            }
        }

        if raw
            .get("random_discard_payment")
            .is_some_and(|v| !v.is_null() && v != &json!(0))
        {
            let rd = parse_random_discard_payment(ctx, ability, raw)?;
            if rd > 0 {
                if graveyard
                    || flags.mana_ability
                    || flags.sorcery_speed
                    || untap_source
                    || loyalty_delta.is_some()
                    || energy_payment > 0
                    || supplemental.is_some()
                {
                    return Err(LoweringError::native(
                        "random_discard_payment requires a battlefield stack activation without conflicting sibling costs",
                    ));
                }
                let cost_spec = CostSpec {
                    random_discard: rd,
                    ..Default::default()
                };
                cost_spec
                    .validate_for_activation()
                    .map_err(|err| LoweringError::native(err.to_string()))?;
                random_discard = rd;
                supplemental = Some(cost_spec);
                expected.insert(
                    "random_discard_payment".into(),
                    raw["random_discard_payment"].clone(),
                );
            }
        }

        if let Some(raw_reduction) = raw
            .get("ability_local_mana_reduction")
            .filter(|v| !v.is_null())
        {
            if let Ok(adjustment) = lower_local_mana_adjustment(ctx, raw_reduction) {
                if adjustment.scaling.is_target_creature_power() {
                    use np_card_program::artifacts::activation_requirements::ActivationManaScaling;
                    let clause = match &adjustment.scaling {
                        ActivationManaScaling::TargetCreaturePower =>
                            "This ability costs {X} less to activate, where X is the power of the creature it targets.".to_owned(),
                        ActivationManaScaling::TargetCreaturePowerAtMost { maximum } => format!(
                            "This ability costs {{1}} less to activate if it targets a creature with power {maximum} or less."
                        ),
                        _ => return Err(LoweringError::native("invalid target power price")),
                    };
                    let oracle = ctx.face.map_or(ctx.record.oracle_text.as_str(), |face| face.oracle_text.as_str());
                    if !ability.has_capability("activation.mana_cost.ability_local_target_value")
                        || !meta.oracle_line.ends_with(&format!(". {clause}"))
                        || oracle.lines().nth(meta.line_index as usize).map(str::trim) != Some(meta.oracle_line.as_str())
                    {
                        return Err(LoweringError::native("activation target power price differs from its pinned source line"));
                    }
                }
                if let np_card_program::artifacts::activation_requirements::ActivationManaScaling::
                    AnyOpponentNonbasicLandThreshold { minimum } = &adjustment.scaling
                {
                    let label = "Opponent nonbasic-land activation reduction";
                    let oracle = np_lower_cast_perms::cast_permissions::verified_front_text(ctx, ability, label)?;
                    let clause = ". This ability costs {4} less to activate if an opponent controls four or more nonbasic lands.";
                    if *minimum != 4 || adjustment.mana.generic != 4
                        || !meta.oracle_line.ends_with(clause)
                        || oracle.lines().nth(meta.line_index as usize).map(str::trim) != Some(meta.oracle_line.as_str())
                    {
                        return Err(LoweringError::native(format!("{label} differs from its pinned source line")));
                    }
                }
                requirements.local_mana_adjustment = Some(adjustment);
                expected.insert("ability_local_mana_reduction".into(), raw_reduction.clone());
            }
        }

        if requirements.local_mana_adjustment.is_none()
            && let Some(per_legendary) = raw
                .get("generic_reduction_per_legendary_creature")
                .and_then(Value::as_u64)
                .filter(|&v| v > 0)
        {
            if let Ok(adjustment) = lower_legendary_creature_reduction(ctx, per_legendary) {
                requirements.local_mana_adjustment = Some(adjustment);
                expected.insert(
                    "generic_reduction_per_legendary_creature".into(),
                    json!(per_legendary),
                );
            }
        }

        if let Some(raw_conditions) = raw.get("activation_conditions") {
            let cond_list = raw_conditions.as_array().ok_or_else(|| {
                LoweringError::native("activation_conditions must be a JSON array")
            })?;
            if !cond_list.is_empty() {
                controlled_step_window = requirements::controlled_step_window(ctx, ability, cond_list)?;
                if controlled_step_window.is_none() {
                    lower_activation_conditions(ctx, cond_list, &mut requirements)?;
                } else if graveyard || flags.mana_ability || flags.sorcery_speed {
                    return Err(LoweringError::native("phase-window action requires a controlled battlefield stack ability"));
                }
                if requirements.minimum_source_power.is_some()
                    && (flags.mana_ability || graveyard || !flags.tap_source
                        || !ability.has_capability("activation.condition.fixed_public_state"))
                {
                    return Err(LoweringError::native("unsupported power-gated activation source"));
                }
                expected.insert("activation_conditions".into(), raw_conditions.clone());
            }
        }

        if let Some(power_up) = checked_power_up_descriptor(ctx, ability, raw, &mut requirements)? {
            expected.insert("power_up".into(), power_up);
        }

        if checked_boast_descriptor(ctx, ability, raw, &mut requirements)? {
            is_boast = true;
            expected.insert("boast".into(), json!(true));
        }

        if let Some(raw_limit) = raw.get("activation_limit") {
            if let Some(limit) = activation_limit_value(ctx, ability, raw_limit)? {
                push_activation_limit(&mut requirements, limit)?;
                expected.insert("activation_limit".into(), raw_limit.clone());
            }
        }

        if raw.get("dynamic_mana_output").is_some_and(|v| !v.is_null()) {
            if !flags.mana_ability || authorities.len() != 1 {
                return Err(LoweringError::native(
                    "dynamic mana needs one exact activated production authority",
                ));
            }
            let output =
                if ctx.schema_version >= 6 && handler_id(authorities[0]) == Some(PUBLIC_QUANTITY) {
                    public_quantity_mana(ctx, ability, authorities[0], raw, &meta, mana)?
                } else if ctx.schema_version >= 6
                    && handler_id(authorities[0]) == Some(STORAGE_SPLIT)
                {
                    lower_storage_split_mana(ctx, ability, authorities[0], raw, &meta, mana)?
                } else if ctx.schema_version >= 6
                    && handler_id(authorities[0]) == Some(LAND_POTENTIAL)
                {
                    lower_land_potential_mana(ctx, ability, authorities[0], raw, &meta, mana)?
                } else if ctx.schema_version >= 6
                    && handler_id(authorities[0]) == Some(LAND_PLAY_OUTPUT)
                {
                    lower_land_play_mana(ctx, ability, authorities[0], raw, &meta, mana)?
                } else {
                    source_chosen_color(ctx, ability, authorities[0], raw, &meta, mana)?
                };
            chosen_output = Some(output);
            expected.insert(
                "dynamic_mana_output".into(),
                raw["dynamic_mana_output"].clone(),
            );
            if handler_id(authorities[0]) == Some(STORAGE_SPLIT)
                && let Some(raw_counter) = raw.get("source_counter_removal_cost")
            {
                expected.insert("source_counter_removal_cost".into(), raw_counter.clone());
            }
        }

        if flags.mana_ability && authorities.len()==1
            && handler_id(authorities[0])==Some(self::mana::EXERT_MANA_SOURCE)
        {
            fixed_mana_aftermath = Some(self::mana::lower_exert_mana_source(
                ctx,ability,authorities[0],raw,&meta,mana,
            )?);
            expected.insert("fixed_mana_result".into(),raw["fixed_mana_result"].clone());
        }
        if flags.mana_ability
            && authorities.len() == 1
            && handler_id(authorities[0]) == Some(FIXED_RESULT)
        {
            if let Some(raw_result) = raw.get("fixed_mana_result") {
                let handler_result = authorities[0]
                    .get("ability")
                    .and_then(Value::as_object)
                    .and_then(|body| body.get("result"));
                fixed_mana_aftermath = self::mana::lower_fixed_mana_aftermath(
                    ctx, ability, authorities[0], raw, &meta, mana,
                )?;
                if handler_result == Some(raw_result)
                    && (fixed_mana_aftermath.is_some() || matches!(
                        raw_result.get("kind").and_then(Value::as_str),
                        Some("damage_controller" | "skip_actor_untap" | "gain_controller_life")
                    ))
                {
                    expected.insert("fixed_mana_result".into(), raw_result.clone());
                }
            }
        }

        let is_conditional_mana_candidate = flags.mana_ability
            && !graveyard
            && supplemental.is_none()
            && !flags.sacrifice_source
            && !exile_source
            && flags.tap_source
            && mana.generic == 0
            && mana.colored == [0; 6]
            && loyalty_delta.is_none()
            && requirements.condition.is_some()
            && requirements.source_counter.is_none()
            && requirements.limit.is_none()
            && requirements.extra_limits.is_empty()
            && requirements.price_options.is_empty()
            && requirements.attachment.is_none()
            && requirements.mana_self_damage.is_none();
        let is_supplemental_mana_candidate = flags.mana_ability
            && !graveyard
            && ctx.schema_version >= 6
            && !exile_source
            && !flags.sorcery_speed
            && loyalty_delta.is_none()
            && requirements.attachment.is_none()
            && requirements.mana_self_damage.is_none()
            && supplemental
                .as_ref()
                .is_some_and(|cost| is_mana_tap_or_sacrifice_supplemental(cost)
                    || cost.is_single_hand_discard())
            && (requirements.is_empty()
                || (requirements.condition.is_some()
                    && requirements.source_counter.is_none()
                    && requirements.limit.is_none()
                    && requirements.extra_limits.is_empty()
                    && requirements.price_options.is_empty()));
        let is_live_power_mana = matches!(&chosen_output, Some(ManaOutput::Scalar {
            amount: np_card_program::artifacts::activation::ScalarManaAmount::SourcePowerCombination, ..
        })) && !graveyard && supplemental.is_none();
        let graveyard_disallowed = graveyard && ctx.schema_version < 6;
        if (!requirements.is_empty() || supplemental.is_some())
            && (graveyard_disallowed
                || (flags.mana_ability
                    && !is_conditional_mana_candidate
                    && !is_supplemental_mana_candidate
                    && !is_live_power_mana && fixed_mana_aftermath.is_none()))
        {
            if !graveyard && flags.mana_ability {
                match np_lower_activations_mana::mana::conditions::try_lower_w8_mana_condition(ctx.schema_version, raw) {
                    Some(Ok(spec)) => {
                        w8_mana_activation = Some(spec);
                    }
                    Some(Err(err)) => {
                        return Err(LoweringError::native(format!(
                            "this activation's checked conditions or selected prices require a battlefield stack ability ({})",
                            err.message
                        )));
                    }
                    None => {
                        return Err(LoweringError::native(
                            "this activation's checked conditions or selected prices require a battlefield stack ability",
                        ));
                    }
                }
            } else {
                return Err(LoweringError::native(
                    "this activation's checked conditions or selected prices require a battlefield stack ability",
                ));
            }
        }
    }

    let is_selected_cost_mana = ctx.schema_version >= 6
        && flags.mana_ability
        && !graveyard
        && !exile_source
        && !flags.sorcery_speed
        && loyalty_delta.is_none()
        && requirements.is_empty()
        && supplemental
            .as_ref()
            .is_some_and(|cost| is_mana_tap_or_sacrifice_supplemental(cost)
                    || cost.is_single_hand_discard())
        && authorities.len() == 1
        && handler_id(authorities[0]) == Some(SELECTED_COST_V3);

    if let Some(search) = raw.get("library_search_types") {
        if search != &json!([]) {
            let is_basic_list = search == &json!(["basic land"]);
            let is_subtype_pair =
                ctx.schema_version >= 6 && basic_land_subtype_pair(search).is_some();
            let effect_tapped_bf = ability.effects.len() == 1
                && ability.effects[0].as_object().is_some_and(|map| {
                    map.get("destination").and_then(Value::as_str) == Some("battlefield")
                        && map.get("enters_tapped_override") == Some(&json!(true))
                });
            let sac_ok = flags.sacrifice_source
                || (ctx.schema_version >= 6
                    && is_basic_list
                    && flags.tap_source
                    && mana_is_nonzero(mana)
                    && effect_tapped_bf);
            if ctx.schema_version < 4
                || (!is_basic_list && !is_subtype_pair)
                || flags.mana_ability
                || flags.sorcery_speed
                || (ctx.schema_version < 5 && !flags.tap_source)
                || !sac_ok
                || ability.target_schema.is_some()
                || ability.effects.len() != 1
                || !is_fixed_basic_land_search(&ability.effects[0], search, ctx.schema_version)
            {
                return Err(LoweringError::native(
                    "the activation's exact typed basic-land search body was not corroborated",
                ));
            }
            expected.insert("library_search_types".into(), search.clone());
        }
    }

    if let Some(waterbend) = raw.get("waterbend") {
        if ctx.schema_version < 6 || graveyard || flags.mana_ability || flags.sorcery_speed
            || !authorities.is_empty() || supplemental.is_some() || mana.generic == 0
            || !ability.has_capability("cost.waterbend.fixed")
            || waterbend != &json!({"schema_version":1, "kind":"waterbend", "generic":mana.generic})
            || ability.cost_schema.as_ref().and_then(|cost| cost.get("waterbend")) != Some(waterbend)
        {
            return Err(LoweringError::native("invalid fixed Waterbend price"));
        }
        requirements.waterbend = Some(mana.generic);
        expected.insert("waterbend".into(), waterbend.clone());
    }
    let loyalty_x = raw.contains_key("loyalty_x")
        || ability.cost_schema.as_ref().is_some_and(|cost| cost.get("loyalty_x").is_some());
    if loyalty_x {
        if loyalty_delta != Some(0) || !has_loyalty_x(ability) || supplemental.is_some()
            || raw.get("loyalty_x") != Some(&Value::Bool(true))
            || !requirements.is_empty() || !authorities.is_empty()
        {
            return Err(LoweringError::native("loyalty X differs from its price declaration"));
        }
        expected.insert("loyalty_x".into(), Value::Bool(true));
        supplemental = Some(CostSpec { loyalty_x: true, ..CostSpec::default() });
    }
    let source_payment = selected_costs::activation_source_payment(ability, raw, ctx.schema_version)?;
    if let Some((field, payment)) = source_payment {
        if graveyard || flags.mana_ability || flags.sorcery_speed || !authorities.is_empty()
            || !requirements.is_empty() || supplemental.is_some()
        {
            return Err(LoweringError::native("source payment requires an ordinary stack activation"));
        }
        requirements.source_payment = Some(payment);
        expected.insert(field.into(), raw[field].clone());
    }
    let draw_price = draw_prices::bind(
        ctx, ability, raw, &meta, flags, mana, &mut requirements,
        supplemental.is_some() || life_payment != 0 || energy_payment != 0
            || exile_source || raw.get("discard_source") == Some(&json!(true)) || untap_source || loyalty_delta.is_some(),
    )?;
    let expected_ability = Value::Object(expected);
    let expected_catalog = catalog_envelope(expected_ability.clone());
    if !catalog_matches(catalog, expected_ability) {
        // Check if this is a mismatched restricted Equip carrier before falling back.
        if raw.get("builtin_semantic_key").and_then(Value::as_str) == Some("builtin:equip")
            && ctx.schema_version >= 6
            && raw
                .get("target_schema")
                .and_then(Value::as_object)
                .and_then(|schema| schema.get("supertypes_any"))
                == Some(&json!(["legendary"]))
        {
            return Err(LoweringError::upstream(
                "Restricted Equip activation differs from its verified upstream declaration",
            ));
        }
        if let Some(field) = describe_unported_catalog_field(raw) {
            return Err(LoweringError::native(format!(
                "activation catalog retains unported payment or requirement field: {field}"
            )));
        }
        return Err(LoweringError::native(
            "activation catalog retains an unported condition, payment or handler field",
        ));
    }

    let cost = ActivationCost {
        mana,
        tap_source: flags.tap_source,
        untap_source,
        sacrifice_source: flags.sacrifice_source,
        exile_source,
        discard_source: false,
        life_payment,
        loyalty_delta,
        crew_power: None,
        energy_payment,
        // `selected_cost` stays fail-closed (None) until `actions::activation` executes it.
        selected_cost: None,
        station: None,
    };

    let spend_restriction = match raw.get("mana_spend_restriction").filter(|v| !v.is_null()) {
        None => None,
        Some(value)
            if ctx.schema_version >= 6
                && flags.mana_ability
                && authorities.len() == 1
                && handler_id(authorities[0]) == Some(CHOSEN_COLOR) =>
        {
            Some(parse_chosen_color_spend_restriction(
                ctx.schema_version,
                ability,
                authorities[0],
                value,
            )?)
        }
        Some(value)
            if ctx.schema_version >= 6
                && !flags.mana_ability
                && loyalty_delta.is_some()
                && ability.effects.iter().any(|effect| {
                    effect
                        .as_object()
                        .and_then(|map| map.get("spend_restriction"))
                        == Some(value)
                }) =>
        {
            parse_mana_spend_restriction(ctx.schema_version, value, true, true)?;
            None
        }
        Some(value) if flags.mana_ability && authorities.len() == 1
            && handler_id(authorities[0]) == Some(self::mana::EXERT_MANA_SOURCE)
            && fixed_mana_aftermath.as_ref().is_some_and(|(_, rider)|
                *rider == np_card_program::artifacts::activation_requirements::ManaAftermath::ExertSource)
            && value.as_str() == Some("mana-spend-rule-v2|creature_temporary_haste") =>
        {
            Some(ManaSpendRestriction::CreatureCastRider(
                np_card_program::artifacts::activation::CreatureCastManaRider::TemporaryHaste
            ))
        }
        Some(value) if flags.mana_ability && authorities.len() == 1
            && self::mana::is_fixed_typed_spend_handler(authorities[0]) =>
        {
            Some(self::mana::parse_fixed_typed_spend_restriction(
                ctx.schema_version, ability, &meta, value,
            )?)
        }
        Some(value) => {
            let bound = if flags.mana_ability && authorities.len() == 1
                && handler_id(authorities[0]) == Some(self::catalog::FIXED)
            {
                self::mana::parse_source_bound_spend_restriction(
                    ctx.schema_version, ability, &meta, value,
                )?
            } else {
                None
            };
            Some(match bound {
                Some(restriction) => restriction,
                None => parse_mana_spend_restriction(
                    ctx.schema_version,
                    value,
                    flags.mana_ability,
                    has_mana_spend_restriction_proof(ctx.schema_version, ability, raw)
                        || self::mana::has_printed_dragon_storage_restriction(ctx, ability, raw, &meta),
                )?,
            })
        }
    };

    // Canonical Equip (including restricted-Equip and equip-planeswalker verification).
    if canonical_equip(
        ctx,
        ability,
        catalog,
        &expected_catalog,
        raw,
        &meta,
        flags,
        mana,
    )? {
        let equip_requirements_ok = requirements.condition.is_none()
            && requirements.source_counter.is_none()
            && requirements.mana_self_damage.is_none()
            && requirements.attachment.is_none()
            && requirements.extra_limits.is_empty()
            && requirements.price_options.is_empty()
            && (requirements.limit.is_none()
                || (raw.get("builtin_semantic_key").and_then(Value::as_str)
                    == Some("builtin:equip")
                    && verified_restricted_equip_target_schema(raw).is_some()
                    && requirements.limit == Some(ActivationUseLimit::OncePerTurn)));
        if ability.handlers.len() != 1
            || !equip_requirements_ok
            || supplemental.is_some()
            || life_payment > 0
            || loyalty_delta.is_some()
        {
            return Err(LoweringError::native(
                "Equip source carries an unported activation handler",
            ));
        }
        let activation = ActivationSpec {
            access: ActivationAccess::BattlefieldController,
            timing: ActivationTiming::Sorcery,
            cost,
            result: ActivationResult::Stack,
            spend_restriction: None,
            requirements,
        };
        activation.validate(None).map_err(LoweringError::native)?;
        return Ok(Some(AbilityKind::Activated { activation }));
    }

    // Granted Equip activation (schema-v6).
    if ctx.schema_version >= 6 {
        if let Some(face) = ctx.face {
            if ability
                .ability_id
                .starts_with(&format!("ability:granted:{}:", face.face_id))
                && GRANTED_EQUIP_CAPABILITIES
                    .iter()
                    .all(|cap| ability.has_capability(cap))
            {
                if ability.handlers.len() != 1
                    || !requirements.is_empty()
                    || supplemental.is_some()
                    || life_payment > 0
                    || loyalty_delta.is_some()
                {
                    return Err(LoweringError::native(
                        "Granted Equip source carries an unported activation handler or requirement",
                    ));
                }
                let attachment = granted_equip_activation(ctx, ability, raw, &meta, mana)?;
                let activation = ActivationSpec {
                    access: ActivationAccess::BattlefieldController,
                    timing: ActivationTiming::Sorcery,
                    cost,
                    result: ActivationResult::Stack,
                    spend_restriction: None,
                    requirements: ActivationRequirements {
                        attachment: Some(attachment),
                        class_level_equals: None,
                        ..ActivationRequirements::default()
                    },
                };
                activation.validate(None).map_err(LoweringError::native)?;
                return Ok(Some(AbilityKind::GrantedEquip { activation }));
            }
        }
    }

    let scoped_max_speed = np_lower_combat_rules::max_speed::bind_activation(
        ctx, ability, &meta.oracle_line, meta.line_index, &meta.cost_text,
    )?;
    if scoped_max_speed {
        use np_card_program::artifacts::quantity::PublicCondition;
        if requirements.condition.is_some() {
            return Err(LoweringError::native("Max Speed activation retains a second condition"));
        }
        requirements.condition = Some(PublicCondition::ControllerMaxSpeed);
    }
    let has_price_options = !requirements.price_options.is_empty();
    let limit_wire = raw.get("activation_limit").and_then(Value::as_str);
    let mut expected_cost = expected_cost_schema(
        &mana_json,
        &meta.cost_text,
        flags.tap_source,
        flags.sacrifice_source,
        false,
        exile_source,
        life_payment,
        loyalty_delta,
        raw.get("source_counter_removal_cost"),
        if supplemental.is_some() {
            ability
                .cost_schema
                .as_ref()
                .and_then(|schema| schema.get("choices"))
        } else {
            None
        },
        if has_price_options {
            raw.get("complex_symbols")
        } else {
            None
        },
        if has_price_options {
            raw.get("mana_cost_options")
        } else {
            None
        },
        limit_wire,
    );
    if loyalty_x {
        expected_cost.as_object_mut().expect("typed cost").insert("loyalty_x".into(), Value::Bool(true));
    }
    if requirements.waterbend.is_some() {
        expected_cost.as_object_mut().expect("cost schema object")
            .insert("waterbend".into(), raw["waterbend"].clone());
    }
    if let Some((field, _)) = source_payment {
        expected_cost.as_object_mut().expect("cost schema object").insert(field.into(), raw[field].clone());
    }
    if let Some(field) = draw_price {
        expected_cost.as_object_mut().expect("cost schema object").insert(field.into(), json!(1));
    }
    if let Some(local_red) = raw
        .get("ability_local_mana_reduction")
        .filter(|v| !v.is_null() && requirements.local_mana_adjustment.is_some())
    {
        if let Some(obj) = expected_cost.as_object_mut() {
            obj.insert("ability_local_mana_reduction".into(), local_red.clone());
        }
    }
    if let Some(raw_power_up) = raw.get("power_up").filter(|v| !v.is_null()) {
        let has_power_up = requirements.limit == Some(ActivationUseLimit::PowerUpOnce)
            || requirements
                .extra_limits
                .contains(&ActivationUseLimit::PowerUpOnce);
        if has_power_up {
            if let Some(obj) = expected_cost.as_object_mut() {
                obj.insert("power_up".into(), raw_power_up.clone());
            }
        }
    }
    if untap_source {
        if let Some(obj) = expected_cost.as_object_mut() {
            obj.insert("untap_source".into(), json!(true));
        }
    }
    if is_boast {
        if let Some(obj) = expected_cost.as_object_mut() {
            obj.insert("boast".into(), json!(true));
        }
    }
    if announced_x_symbols > 0 {
        if let Some(obj) = expected_cost.as_object_mut() {
            obj.insert("announced_x_symbols".into(), json!(announced_x_symbols));
            if let Some(min_x) = announced_x_minimum {
                obj.insert("announced_x_minimum".into(), json!(min_x));
            }
        }
    }
    if random_discard > 0 {
        if let Some(obj) = expected_cost.as_object_mut() {
            obj.insert("random_discard_payment".into(), json!(random_discard));
        }
    }
    if energy_payment > 0 {
        if let Some(obj) = expected_cost.as_object_mut() {
            obj.insert("energy_payment".into(), json!(energy_payment));
        }
    }
    let mut public_activation_timing: Option<ActivationTiming> = None;
    let mut source_verified_public_timing = None;
    if let Some(public_activation) = ability
        .cost_schema
        .as_ref()
        .and_then(|schema| schema.get("public_activation"))
    {
        let public_double = verified_public_power_double(ctx, ability, public_activation, flags, &meta);
        if public_double {
            source_verified_public_timing = Some(ActivationTiming::Priority);
        }
        if !public_double && ability.active_zone == "battlefield"
            && ability.effects.iter().any(|node| {
                node.get("op").and_then(Value::as_str) == Some("apply_source_characteristics_until_end_of_turn")
                    && node.get("schema_version").and_then(Value::as_u64) == Some(19)
                    && node.get("factor").is_some()
            })
        {
            return Err(LoweringError::native(
                "public stat multiplier needs noncontroller activation access",
            ));
        }
        if is_valid_public_activation_marker(public_activation, flags.sorcery_speed) {
            if let Some(obj) = expected_cost.as_object_mut() {
                obj.insert("public_activation".into(), public_activation.clone());
            }
        } else if let Some(timing) =
            verified_public_timing(ctx, ability, public_activation, flags, &meta)
                .or_else(|| parse_wave5a_public_activation_timing(public_activation, ctx.schema_version, flags))
        {
            if public_activation.get("schema_version").and_then(Value::as_u64) != Some(1) {
                source_verified_public_timing = Some(timing);
            }
            public_activation_timing = Some(timing);
            if let Some(obj) = expected_cost.as_object_mut() {
                obj.insert("public_activation".into(), public_activation.clone());
            }
        }
    }
    let allow_sorcery_stack = ctx.schema_version >= 6
        && !flags.mana_ability
        && ((!graveyard && access == ActivationAccess::BattlefieldController)
            || (graveyard
                && ((exile_source && access == ActivationAccess::GraveyardOwner)
                    || access == ActivationAccess::OwnGraveyard)));
    let verified_equip_key = is_verified_equip_builtin_key(ctx, ability, raw, flags);
    let builtin_key_ok = raw.get("builtin_semantic_key").and_then(Value::as_str)
        == Some(ability.key.as_str())
        || is_verified_gain_life_builtin_key(ctx, ability, raw, flags)
        || verified_equip_key
        || (scoped_max_speed && raw.get("builtin_semantic_key") == Some(&Value::Null));
    let printed_only_price = authorities.is_empty()
        && access == ActivationAccess::BattlefieldController
        && !flags.sacrifice_source && !flags.mana_ability
        && (!flags.sorcery_speed
            || (hooks.implicit_counter_kind_increment_target)(ctx, ability))
        && !untap_source && !exile_source && life_payment == 0 && energy_payment == 0
        && loyalty_delta.is_none() && requirements.is_empty() && supplemental.is_none()
        && !has_price_options && (
            (!flags.tap_source && meta.cost_text == "{3}{W}" && mana == (ManaCost { generic: 3, colored: [1, 0, 0, 0, 0, 0] })
                && (hooks.printed_paid_library_lookup)(ctx, ability))
            || (!flags.tap_source && meta.cost_text == "{2}{R}" && mana == (ManaCost { generic: 2, colored: [0, 0, 0, 1, 0, 0] })
                && (hooks.printed_token_or_planeswalker_damage)(ctx, ability))
            || (flags.tap_source && ability.cost_schema.is_none() && meta.cost_text == "{T}" && mana == zero_mana()
                && (hooks.implicit_blocker_filter_target)(ctx, ability))
            || (flags.tap_source && ability.cost_schema.is_none() && meta.cost_text == "{3}, {T}"
                && mana == (ManaCost { generic: 3, colored: [0; 6] })
                && (hooks.implicit_tap_or_control_target)(ctx, ability))
            || (flags.tap_source && ability.cost_schema.is_none() && meta.cost_text == "{2}{W}, {T}"
                && mana == (ManaCost { generic: 2, colored: [1, 0, 0, 0, 0, 0] })
                && (hooks.implicit_combat_damage_target)(ctx, ability).is_some())
            || (flags.tap_source && flags.sorcery_speed && ability.cost_schema.is_none()
                && meta.cost_text == "{T}" && mana == zero_mana()
                && (hooks.implicit_counter_kind_increment_target)(ctx, ability))
        );
    let cost_schema_ok = printed_only_price || ability.cost_schema.as_ref() == Some(&expected_cost)
        || (!loyalty_x && requirements.waterbend.is_none() && source_payment.is_none() && draw_price.is_none()
            && energy_payment == 0
            && !untap_source
            && !is_boast
            && compact_cost_schema_matches(
                ability.cost_schema.as_ref(),
                mana,
                flags,
                exile_source,
                life_payment,
                loyalty_delta,
                has_price_options,
                supplemental.is_some(),
                requirements.source_counter.is_some(),
                limit_wire.is_some(),
            ));
    let target_schema_ok = ability.target_schema.as_ref().unwrap_or(&Value::Null)
        == raw.get("target_schema").unwrap_or(&Value::Null)
        || (scoped_max_speed && np_lower_combat_rules::max_speed::corroborates_uncopied_activation_targets(
            ctx, ability, raw.get("target_schema"), flags.sorcery_speed,
        ));
    if !builtin_key_ok
        || !cost_schema_ok
        || !target_schema_ok
        || (flags.sorcery_speed && loyalty_delta.is_none() && !allow_sorcery_stack)
    {
        return Err(LoweringError::native(
            "activation price, targets or timing differ from source declarations",
        ));
    }

    if flags.mana_ability {
        if let Some(w8_activation) = w8_mana_activation {
            if authorities.len() != 1
                || !ability.effects.is_empty()
                || ability.target_schema.is_some()
                || chosen_output.is_some()
                || supplemental.is_some()
                || graveyard
                || flags.sorcery_speed
                || exile_source
                || loyalty_delta.is_some()
            {
                return Err(LoweringError::native(
                    "admitted mana condition activation carries an unported handler, target, effect, or rider",
                ));
            }
            let (expected_output, self_damage) = lower_mana_result(
                ctx,
                ability,
                authorities[0],
                raw,
                &meta,
                mana,
                flags.tap_source,
                flags.sacrifice_source,
                life_payment,
            )?;
            if self_damage.is_some()
                || w8_activation.result != ActivationResult::Mana(expected_output)
                || w8_activation.cost != cost
                || w8_activation.spend_restriction != spend_restriction
                || w8_activation.requirements != requirements
            {
                return Err(LoweringError::native(
                    "admitted mana condition activation differs from its authoritative handler or catalog requirements",
                ));
            }
            w8_activation
                .validate_for_version(None, ctx.schema_version)
                .map_err(LoweringError::native)?;
            return Ok(Some(AbilityKind::Activated {
                activation: w8_activation,
            }));
        }
        let storage_pair = ctx.schema_version >= 6
            && chosen_output.as_ref().and_then(ManaOutput::storage_pair).is_some()
            && authorities.len() == 1 && handler_id(authorities[0]) == Some(STORAGE_SPLIT);
        let live_power_mana = matches!(&chosen_output, Some(ManaOutput::Scalar {
            amount: np_card_program::artifacts::activation::ScalarManaAmount::SourcePowerCombination, ..
        }));
        if ctx.schema_version >= 6
            && !flags.tap_source
            && !flags.sorcery_speed
            && ability.target_schema.is_none()
            && !storage_pair
            && !live_power_mana
            && !is_selected_cost_mana
        {
            if spend_restriction == Some(ManaSpendRestriction::SpellFromZone(np_game_types::object::Zone::Graveyard))
                && authorities.len() == 1 && chosen_output.is_none()
                && requirements.is_empty() && supplemental.is_none()
                && ability.effects.is_empty() && !graveyard
                && self::mana::is_life_paid_graveyard_mana(&meta, &cost)
            {
                let (output, damage) = lower_mana_result(
                    ctx, ability, authorities[0], raw, &meta, mana,
                    false, false, life_payment,
                )?;
                if damage.is_some() || output != ManaOutput::FixedBundle([0, 0, 0, 0, 0, 1]) {
                    return Err(LoweringError::native("life-paid graveyard mana requires one colorless unit"));
                }
                let activation = ActivationSpec {
                    access: ActivationAccess::BattlefieldController,
                    timing: ActivationTiming::Priority,
                    cost,
                    result: ActivationResult::Mana(output),
                    spend_restriction,
                    requirements,
                };
                activation.validate_for_version(None, ctx.schema_version).map_err(LoweringError::native)?;
                return Ok(Some(AbilityKind::Activated { activation }));
            }
            let activation = np_lower_activations_mana::mana::non_tap::lower_tap_free_mana_activation(
                ctx.schema_version,
                raw,
                &ability.effects,
            )
            .map_err(|err| {
                LoweringError::native(format!(
                    "the admitted mana source requires a closed tap price and no result rider ({})",
                    err.message
                ))
            })?;
            if authorities.len() != 1
                || !ability.effects.is_empty()
                || chosen_output.is_some()
                || spend_restriction.is_some()
                || !requirements.is_empty()
                || supplemental.is_some()
            {
                return Err(LoweringError::native(
                    "the admitted mana source requires a closed tap price and no result rider",
                ));
            }
            let (expected_output, self_damage) = lower_mana_result(
                ctx,
                ability,
                authorities[0],
                raw,
                &meta,
                mana,
                flags.tap_source,
                flags.sacrifice_source,
                life_payment,
            )?;
            if self_damage.is_some()
                || activation.result != ActivationResult::Mana(expected_output)
                || activation.cost != cost
            {
                return Err(LoweringError::native(
                    "tap-free mana activation differs from its authoritative handler",
                ));
            }
            activation
                .validate_for_version(None, ctx.schema_version)
                .map_err(LoweringError::native)?;
            return Ok(Some(AbilityKind::Activated { activation }));
        }
        if authorities.len() != 1
            || (!flags.tap_source && !is_selected_cost_mana && !storage_pair && !live_power_mana)
            || flags.sorcery_speed
            || !ability.effects.is_empty()
            || ability.target_schema.is_some()
        {
            return Err(LoweringError::native(
                "the admitted mana source requires a closed tap price and no result rider",
            ));
        }
        let mut mana_life_gain = None;
        let mana_aftermath = fixed_mana_aftermath.as_ref().map(|(_, rider)| *rider);
        let (output, self_damage, skip_actor_untap) = match chosen_output {
            Some(output) => {
                if flags.sacrifice_source && !output.is_source_counter_sacrifice_output() {
                    return Err(LoweringError::native(
                        "dynamic mana output does not support sacrifice_source",
                    ));
                }
                (output, None, false)
            }
            None if fixed_mana_aftermath.is_some() =>
                (fixed_mana_aftermath.expect("verified fixed aftermath").0, None, false),
            None if raw.get("fixed_mana_result").and_then(|r| r.get("kind"))
                .and_then(Value::as_str) == Some("gain_controller_life") => {
                if !flags.tap_source || flags.sacrifice_source || life_payment != 0
                    || requirements != ActivationRequirements::default()
                {
                    return Err(LoweringError::native("life-gain mana requires a plain tap"));
                }
                let (out, gain) = self::mana::fixed_life_gain(ctx, ability, authorities[0], raw, &meta, mana)?;
                mana_life_gain = Some(gain);
                (out, None, false)
            }
            None if is_skip_actor_untap_fixed_result(authorities[0]) => {
                if !flags.tap_source || flags.sacrifice_source {
                    return Err(LoweringError::native(
                        "skip-actor-untap mana requires a tap-only non-sacrifice cost",
                    ));
                }
                let output =
                    skip_actor_untap_result(ctx, ability, authorities[0], raw, &meta, mana)?;
                (output, None, true)
            }
            None => {
                let (output, self_damage) = lower_mana_result(
                    ctx,
                    ability,
                    authorities[0],
                    raw,
                    &meta,
                    mana,
                    flags.tap_source,
                    flags.sacrifice_source,
                    life_payment,
                )?;
                (output, self_damage, false)
            }
        };
        let is_dynamic_quantity = ctx.schema_version >= 6 && output.is_dynamic();
        if mana_is_nonzero(mana) {
            if ctx.schema_version < 3 {
                return Err(LoweringError::native(
                    "priced mana requires the current native bundle version",
                ));
            }
            validate_priced_mana_input(cost.clone(), &output)
                .map_err(|err| LoweringError::native(err.to_string()))?;
        }
        if matches!(
            spend_restriction,
            Some(ManaSpendRestriction::CreatureSpellOnly)
        ) && !is_dynamic_quantity
            && (mana_is_nonzero(mana)
                || flags.sacrifice_source
                || !matches!(
                    &output,
                    ManaOutput::OneFrom(ManaColorDomain::FixedColors(colors))
                        if colors.as_slice() == &ManaColor::ALL[..5]
                ))
            && (ctx.schema_version < 6 || output.validate().is_err())
        {
            return Err(LoweringError::native(
                "restricted tap requires a wholly fixed five-color output domain",
            ));
        }
        if self_damage.is_some() && requirements.condition.is_some() {
            return Err(LoweringError::native(
                "conditional mana activation cannot also deal mana self-damage",
            ));
        }
        if skip_actor_untap && requirements.condition.is_some() {
            return Err(LoweringError::native(
                "conditional mana activation cannot also skip actor untap",
            ));
        }
        let mana_requirements = ActivationRequirements {
            condition: requirements.condition,
            source_counter: requirements.source_counter,
            limit: requirements.limit,
            extra_limits: requirements.extra_limits,
            price_options: requirements.price_options,
            mana_life_gain,
            mana_aftermath,
            mana_self_damage: self_damage,
            skip_actor_untap,
            class_level_equals: None,
            ..ActivationRequirements::default()
        };
        let activation = ActivationSpec {
            access: ActivationAccess::BattlefieldController,
            timing: ActivationTiming::Priority,
            cost,
            result: ActivationResult::Mana(output),
            spend_restriction,
            requirements: mana_requirements,
        };
        activation
            .validate_for_version(supplemental.as_ref(), ctx.schema_version)
            .map_err(LoweringError::native)?;
        return Ok(Some(AbilityKind::Activated { activation }));
    }

    if access != ActivationAccess::BattlefieldController {
        if public_activation_timing.is_some() {
            return Err(LoweringError::native(
                "wave 5A public activation timing requires a battlefield stack ability",
            ));
        }
        let timing = if flags.sorcery_speed {
            ActivationTiming::Sorcery
        } else {
            ActivationTiming::Priority
        };
        if raw.get("fixed_mana_outputs") != Some(&json!([]))
            || raw.get("color_set_mana_output") != Some(&Value::Null)
            || spend_restriction.is_some()
            || (ability.effects.is_empty()
                && !(ctx.schema_version >= 6 && !ability.modes.is_empty()))
        {
            return Err(LoweringError::native(
                "other-zone stack activation requires a closed non-mana body and effect",
            ));
        }
        return stack_activation_for_version(
            ctx.schema_version,
            access,
            timing,
            cost,
            if ctx.schema_version >= 6 {
                requirements
            } else {
                ActivationRequirements::default()
            },
            if ctx.schema_version >= 6 {
                supplemental.as_ref()
            } else {
                None
            },
        )
        .map(Some);
    }

    if loyalty_delta.is_some() {
        if public_activation_timing.is_some() {
            return Err(LoweringError::native(
                "loyalty activation always uses sorcery timing and rejects public activation timing overrides",
            ));
        }
        if ability.handlers.len() != 1
            || raw.get("fixed_mana_outputs") != Some(&json!([]))
            || raw.get("color_set_mana_output") != Some(&Value::Null)
        {
            return Err(LoweringError::native(
                "loyalty activation carries an unported handler or mana output",
            ));
        }
        return stack_activation_for_version(
            ctx.schema_version,
            ActivationAccess::BattlefieldController,
            ActivationTiming::Sorcery,
            cost,
            requirements,
            supplemental.as_ref(),
        )
        .map(Some);
    }

    let aura_self_bounce = authorities.len() == 1
        && handler_id(authorities[0]) == Some(SELF_ZONE_MOVE)
        && is_aura_self_bounce_return(
            ctx,
            ability,
            authorities[0],
            raw,
            mana,
            flags,
            exile_source,
            life_payment,
            loyalty_delta,
            &requirements,
            supplemental.as_ref(),
        );

    let has_paid_price = requirements.source_payment.is_some()
        || flags.tap_source
        || flags.sacrifice_source
        || exile_source
        || mana_is_nonzero(mana)
        || life_payment > 0
        || energy_payment > 0
        || supplemental.is_some()
        || requirements.source_counter.is_some()
        || has_price_options;
    let allow_zero_mana_stack = ctx.schema_version >= 6
        && !flags.mana_ability
        && !ability.effects.is_empty()
        && cost_schema_ok
        && !mana_is_nonzero(mana)
        && meta.cost_text.trim() == "{0}"
        && raw.get("uncompiled_costs") == Some(&json!([]))
        && raw.get("choices") == Some(&json!([]));

    let station_costs_clear = flags.sorcery_speed
        && !flags.mana_ability
        && !flags.tap_source
        && !flags.sacrifice_source
        && !exile_source
        && !untap_source
        && life_payment == 0
        && energy_payment == 0
        && loyalty_delta.is_none()
        && !mana_is_nonzero(mana)
        && requirements.is_empty();
    let verified_station = station_costs_clear
        && is_verified_station_activation(
            ctx,
            ability,
            &authorities,
            &meta,
            supplemental.as_ref(),
        );

    if (ability.handlers.len() != 1 && !aura_self_bounce && !verified_station)
        || raw.get("fixed_mana_outputs") != Some(&json!([]))
        || raw.get("color_set_mana_output") != Some(&Value::Null)
        || (!has_paid_price && !allow_zero_mana_stack)
        || (ability.effects.is_empty() && !(ctx.schema_version >= 6 && !ability.modes.is_empty()))
    {
        return Err(LoweringError::native(
            "ordinary activation requires an admitted paid price and ordered result",
        ));
    }

    if controlled_step_window.is_some() && (public_activation_timing.is_some()
        || access != ActivationAccess::BattlefieldController)
    {
        return Err(LoweringError::native("phase-window action cannot transfer activation access"));
    }
    let timing = if let Some(override_timing) = controlled_step_window.or(public_activation_timing) {
        override_timing
    } else if flags.sorcery_speed {
        ActivationTiming::Sorcery
    } else {
        ActivationTiming::Priority
    };
    if verified_equip_key && requirements.attachment.is_none() {
        requirements.attachment = Some(AttachmentActivation::Equip);
    }
    let public_prevention = (hooks.self_prevention_suspension_price)(ctx, ability).is_some_and(|amount|
            timing == ActivationTiming::Priority && mana.generic == amount && mana.colored == [0; 6]
                && !cost.reserves_source() && !cost.has_non_mana_payment()
                && supplemental.is_none() && authorities.is_empty() && requirements.is_empty());
    let public_destroy = ctx.schema_version >= 6
        && ability.has_capability("activation.permission.public_battlefield")
        && ability.cost_schema.as_ref().and_then(|cost| cost.get("public_activation"))
            == Some(&json!({"schema_version":1,"timing":"priority"}))
        && ability.effects == [
            json!({"op":"destroy","card":"$source.zone_object"}),
            json!({"op":"schedule_turn_skip","player":"$controller",
                "spec":{"boundary":"turn","count":1,"scope":"next"}}),
        ];
    stack_activation_for_version(
        ctx.schema_version,
        if public_destroy || public_prevention || source_verified_public_timing.is_some() {
            ActivationAccess::BattlefieldAnyPlayer
        } else {
            ActivationAccess::BattlefieldController
        },
        timing,
        cost,
        requirements,
        supplemental.as_ref(),
    )
    .map(Some)
}

fn is_verified_station_activation(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    authorities: &[&Value],
    meta: &SourceMeta,
    supplemental: Option<&CostSpec>,
) -> bool {
    if ctx.schema_version < 6
        || !ability.has_capability(np_lower_layouts::battles_vehicles::STATION_CAPABILITY)
        || ability.effects.len() != 1
        || np_lower_layouts::battles_vehicles::validate_station_op(&ability.effects[0]).is_err()
        || !supplemental.is_some_and(is_station_object_cost)
        || authorities.len() != 1
    {
        return false;
    }
    let Some(auth) = authorities[0].as_object() else {
        return false;
    };
    if auth.len() != 4
        || auth.get("handler_id").and_then(Value::as_str)
            != Some(np_lower_layouts::battles_vehicles::STATION_HANDLER_ID)
        || auth.get("schema_version").and_then(Value::as_u64) != Some(1)
        || auth.get("event").and_then(Value::as_str) != Some("activate")
    {
        return false;
    }
    let Some(body) = auth.get("ability").and_then(Value::as_object) else {
        return false;
    };
    body.len() == 3
        && body.get("ability_id").and_then(Value::as_str) == Some(meta.ability_id.as_str())
        && body.get("line_index").and_then(Value::as_u64) == Some(u64::from(meta.line_index))
        && body.get("oracle_line").and_then(Value::as_str) == Some(meta.oracle_line.as_str())
}

/// Return the canonical target and effect payload for an admitted Equip or Reconfigure activation.
pub fn equip_payload(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    hooks: &ActivationHooks<'_>,
) -> LoweringResult<Option<(Vec<TargetRequirement>, Vec<Operation>)>> {
    if ability.handlers.len() != 1 {
        return Ok(None);
    }
    let Some(raw) = ability.handlers[0]
        .get("ability")
        .and_then(Value::as_object)
    else {
        return Ok(None);
    };
    let builtin_key = raw.get("builtin_semantic_key").and_then(Value::as_str);
    let is_equip = builtin_key == Some("builtin:equip")
        || (ctx.schema_version >= 6 && builtin_key == Some("builtin:equip-planeswalker"));
    let is_reconfigure = ctx.schema_version >= 6 && ability.has_capability(RECONFIGURE_CAPABILITY);
    if !is_equip && !is_reconfigure {
        return Ok(None);
    }
    let Some(AbilityKind::Activated { activation }) = lower_activation(ctx, ability, hooks)? else {
        return Err(LoweringError::native(
            "unsupported Equip activation carrier",
        ));
    };
    if activation.timing != ActivationTiming::Sorcery {
        return Err(LoweringError::native(
            "unsupported Equip activation carrier",
        ));
    }
    if is_reconfigure {
        return match activation.requirements.attachment {
            Some(AttachmentActivation::ReconfigureAttach) => {
                let targets = (hooks.lower_targets)(ctx, &reconfigure_target_schema())?;
                Ok(Some((targets, vec![Operation::AttachSource { target: 0 }])))
            }
            Some(AttachmentActivation::ReconfigureUnattach) => {
                Ok(Some((Vec::new(), vec![Operation::UnattachSource])))
            }
            _ => Err(LoweringError::native(
                "unsupported Reconfigure activation payload",
            )),
        };
    }
    let target_schema = if ctx.schema_version >= 6
        && builtin_key == Some("builtin:equip-planeswalker")
    {
        equip_planeswalker_target_schema()
    } else if ctx.schema_version >= 6 {
        verified_restricted_equip_target_schema(raw).unwrap_or_else(equip_target_schema)
    } else {
        equip_target_schema()
    };
    let targets = (hooks.lower_targets)(ctx, &target_schema)?;
    Ok(Some((targets, vec![Operation::AttachSource { target: 0 }])))
}


#[cfg(test)]
mod zero_mana_tests {
    use super::*;
    fn lower_activation(ctx: &LoweringContext<'_>, ability: &AbilityIR) -> LoweringResult<Option<AbilityKind>> {
        super::lower_activation(ctx, ability, &noop_hooks())
    }
    use self::catalog::{ActivationFlags, expected_catalog_map};
    use np_lowering_input::input::{CardProgram, CardRecord, FaceIR};

    fn make_ctx(abilities: Vec<AbilityIR>) -> (CardRecord, CardProgram) {
        let face = FaceIR {
            face_id: "front".to_string(),
            name: "Zero Test".to_string(),
            type_line: "Creature".to_string(),
            ..FaceIR::default()
        };
        let record = CardRecord {
            oracle_id: "00000000-0000-0000-0000-000000000009".to_string(),
            name: "Zero Test".to_string(),
            layout: "normal".to_string(),
            type_line: "Creature".to_string(),
            ..CardRecord::default()
        };
        let program = CardProgram {
            oracle_id: record.oracle_id.clone(),
            trust_level: "trusted".to_string(),
            abilities,
            faces: vec![face],
            ..CardProgram::default()
        };
        (record, program)
    }

    fn zero_mana_ability(cost_text: &str, effects: Vec<Value>) -> AbilityIR {
        let key = "00000000-0000-0000-0000-000000000009:ability:ab1".to_string();
        let meta = SourceMeta {
            ability_id: "ab1".to_string(),
            line_index: 0,
            oracle_line: format!("{cost_text}: Effect."),
            cost_text: cost_text.to_string(),
            effect_text: "Effect.".to_string(),
        };
        let mana_json = mana_cost_to_json(zero_mana());
        let flags = ActivationFlags {
            tap_source: false,
            sacrifice_source: false,
            mana_ability: false,
            sorcery_speed: false,
        };
        let mut seed = Map::new();
        seed.insert("builtin_semantic_key".into(), json!(&key));
        seed.insert("fixed_mana_outputs".into(), json!([]));
        seed.insert("color_set_mana_output".into(), Value::Null);
        seed.insert("mana_spend_restriction".into(), Value::Null);
        seed.insert("target_schema".into(), Value::Null);
        let payload = expected_catalog_map(&meta, &mana_json, flags, &seed);
        let cost_schema = expected_cost_schema(
            &mana_json,
            cost_text,
            false,
            false,
            false,
            false,
            0,
            None,
            None,
            None,
            None,
            None,
            None,
        );
        AbilityIR {
            key,
            ability_id: "ability:ab1".to_string(),
            face_id: Some("front".to_string()),
            event: "activate".to_string(),
            active_zone: "battlefield".to_string(),
            trust_level: "trusted".to_string(),
            capability_dependencies: vec![],
            effects,
            handlers: vec![catalog_envelope(Value::Object(payload))],
            cost_schema: Some(cost_schema),
            ..AbilityIR::default()
        }
    }

    #[test]
    fn v6_zero_mana_stack_activation_is_gated_by_schema_cost_and_effects() {
        let eff = vec![json!({"op": "life", "player": "$controller", "delta": 1})];
        let (rec, prog) = make_ctx(vec![zero_mana_ability("{0}", eff.clone())]);

        // Schema v5 still rejects zero-mana stack activations.
        let v5 = LoweringContext::new(&rec, &prog, 5);
        assert!(lower_activation(&v5, &prog.abilities[0]).is_err());

        // Schema v6 admits verified `{0}:` stack activation with non-empty effects.
        // Runtime ActivationSpec::validate support pairs with W6M4E-RT-ZeroManaAct.
        let v6 = LoweringContext::new(&rec, &prog, 6);
        let lowered = lower_activation(&v6, &prog.abilities[0]);
        assert!(
            lowered.is_ok(),
            "expected v6 {{0}}: stack activation to lower: {lowered:?}"
        );

        // Empty effects remain rejected on v6.
        let (rec_empty, prog_empty) = make_ctx(vec![zero_mana_ability("{0}", vec![])]);
        let v6_empty = LoweringContext::new(&rec_empty, &prog_empty, 6);
        assert!(lower_activation(&v6_empty, &prog_empty.abilities[0]).is_err());

        // Empty/non-`{0}` cost text remains rejected on v6.
        let (rec_blank, prog_blank) = make_ctx(vec![zero_mana_ability("", eff.clone())]);
        let v6_blank = LoweringContext::new(&rec_blank, &prog_blank, 6);
        assert!(lower_activation(&v6_blank, &prog_blank.abilities[0]).is_err());

        // Mismatched cost_schema remains rejected on v6.
        let mut bad = zero_mana_ability("{0}", eff);
        bad.cost_schema = Some(json!({"mana": "{1}"}));
        let (rec_bad, prog_bad) = make_ctx(vec![bad]);
        let v6_bad = LoweringContext::new(&rec_bad, &prog_bad, 6);
        assert!(lower_activation(&v6_bad, &prog_bad.abilities[0]).is_err());
    }

    fn timed_stack_ability(sorcery_speed: bool, public_activation: Value) -> AbilityIR {
        let key = "00000000-0000-0000-0000-000000000009:ability:ab1".to_string();
        let mana = np_card_program::artifacts::ManaCost {
            generic: 1,
            colored: [0; 6],
        };
        let meta = SourceMeta {
            ability_id: "ab1".to_string(),
            line_index: 0,
            oracle_line: "{1}: Effect.".to_string(),
            cost_text: "{1}".to_string(),
            effect_text: "Effect.".to_string(),
        };
        let mana_json = mana_cost_to_json(mana);
        let flags = ActivationFlags {
            tap_source: false,
            sacrifice_source: false,
            mana_ability: false,
            sorcery_speed,
        };
        let mut seed = Map::new();
        seed.insert("builtin_semantic_key".into(), json!(&key));
        seed.insert("fixed_mana_outputs".into(), json!([]));
        seed.insert("color_set_mana_output".into(), Value::Null);
        seed.insert("mana_spend_restriction".into(), Value::Null);
        seed.insert("target_schema".into(), Value::Null);
        let payload = expected_catalog_map(&meta, &mana_json, flags, &seed);
        let mut cost_schema = expected_cost_schema(
            &mana_json,
            "{1}",
            false,
            false,
            false,
            false,
            0,
            None,
            None,
            None,
            None,
            None,
            None,
        );
        cost_schema
            .as_object_mut()
            .expect("cost_schema object")
            .insert("public_activation".into(), public_activation);
        AbilityIR {
            key,
            ability_id: "ability:ab1".to_string(),
            face_id: Some("front".to_string()),
            event: "activate".to_string(),
            active_zone: "battlefield".to_string(),
            trust_level: "trusted".to_string(),
            capability_dependencies: vec![],
            effects: vec![json!({"op": "life", "player": "$controller", "delta": 1})],
            handlers: vec![catalog_envelope(Value::Object(payload))],
            cost_schema: Some(cost_schema),
            ..AbilityIR::default()
        }
    }

    #[test]
    fn opponent_sorcery_catalog_qualification_preserves_public_access() {
        let mut ability = timed_stack_ability(true, json!({"schema_version":3,"timing":"opponents_sorcery"}));
        ability.capability_dependencies = vec!["activation.permission.public_battlefield".into()];
        ability.effects = vec![json!({"op":"destroy","card":"$source.zone_object"})];
        let (mut record, mut program) = make_ctx(vec![ability]);
        let source = "{1}: Destroy this Aura. Only your opponents may activate this ability and only as a sorcery.";
        record.oracle_text = source.into();
        program.faces[0].oracle_text = source.into();
        let catalog = &mut program.abilities[0].handlers[0]["ability"];
        catalog["oracle_line"] = json!("{1}: Destroy this Aura. Activate only as a sorcery.");
        catalog["effect_text"] = json!("Destroy this Aura. Activate only as a sorcery.");
        let lower = |program: &CardProgram| {
            let ctx = LoweringContext::new(&record, program, 6);
            lower_activation(&ctx, &program.abilities[0])
        };
        assert!(matches!(lower(&program).unwrap(), Some(AbilityKind::Activated { activation })
            if activation.access == ActivationAccess::BattlefieldAnyPlayer
                && activation.timing == ActivationTiming::SourceOpponentsSorcery
                && activation.cost.mana.generic == 1));
        program.abilities[0].handlers[0]["ability"]["oracle_line"] =
            json!("{1}: Draw a card. Activate only as a sorcery.");
        assert!(lower(&program).is_err());
    }

    #[test]
    fn public_step_price_requires_matching_pinned_source_clause() {
        let marker = json!({"schema_version": 2, "timing": "activators_draw_step"});
        let mut ability = timed_stack_ability(false, marker);
        ability.capability_dependencies = vec![
            "activation.permission.public_battlefield".into(),
            "activation.permission.public_step_window".into(),
        ];
        ability.effects = vec![json!({"op": "draw", "player": "$controller", "count": 1, "private": true})];
        let (mut record, mut program) = make_ctx(vec![ability]);
        let printed = "{1}: Effect. Any player may activate this ability but only during their draw step.";
        record.oracle_text = printed.into();
        for face in &mut program.faces {
            face.oracle_text = printed.into();
        }
        let ctx = LoweringContext::new(&record, &program, 6);
        assert!(matches!(lower_activation(&ctx, &program.abilities[0]).unwrap(),
            Some(AbilityKind::Activated { activation })
                if activation.access == ActivationAccess::BattlefieldAnyPlayer
                    && activation.timing == ActivationTiming::ActivatorsDrawStep
                    && activation.cost.mana.generic == 1));

        let marker = program.abilities[0].cost_schema.as_mut().unwrap().get_mut("public_activation").unwrap();
        marker["timing"] = json!("any_upkeep");
        let wrong_timing = LoweringContext::new(&record, &program, 6);
        assert!(lower_activation(&wrong_timing, &program.abilities[0]).is_err());
    }

    #[test]
    fn public_stat_multiplier_cannot_become_controller_only() {
        let mut ability = timed_stack_ability(false, json!({"schema_version":1,"timing":"priority"}));
        ability.effects = vec![json!({
            "op":"apply_source_characteristics_until_end_of_turn","schema_version":19,
            "card":"$source.zone_object","factor":2,"stat":"power"
        })];
        let (record, program) = make_ctx(vec![ability.clone()]);
        let ctx = LoweringContext::new(&record, &program, 6);
        assert!(lower_activation(&ctx, &program.abilities[0]).unwrap_err()
            .message.contains("noncontroller activation access"));
        ability.cost_schema.as_mut().unwrap().as_object_mut().unwrap().remove("public_activation");
        let (record, program) = make_ctx(vec![ability]);
        let ctx = LoweringContext::new(&record, &program, 6);
        assert!(matches!(lower_activation(&ctx, &program.abilities[0]), Ok(Some(AbilityKind::Activated { .. }))));
    }

    #[test]
    fn wave5a_public_activation_timings_lower_on_v6_and_fail_closed_otherwise() {
        let cases = [
            ("any_upkeep", false, ActivationTiming::AnyUpkeep),
            (
                "activators_draw_step",
                false,
                ActivationTiming::ActivatorsDrawStep,
            ),
            ("opponents_sorcery", true, ActivationTiming::OpponentsSorcery),
        ];
        for (wire, sorcery_speed, expected_timing) in cases {
            let marker = json!({"schema_version": 1, "timing": wire});
            let (rec, prog) = make_ctx(vec![timed_stack_ability(sorcery_speed, marker)]);
            let v6 = LoweringContext::new(&rec, &prog, 6);
            let AbilityKind::Activated { activation } = lower_activation(&v6, &prog.abilities[0])
                .unwrap_or_else(|err| panic!("expected v6 {wire} to lower: {err:?}"))
                .expect("expected Some(Activated)")
            else {
                panic!("expected Activated for {wire}");
            };
            assert_eq!(activation.timing, expected_timing);

            // Schema v5 rejects Wave 5A timings.
            let v5 = LoweringContext::new(&rec, &prog, 5);
            assert!(lower_activation(&v5, &prog.abilities[0]).is_err());

            // Mismatched sorcery_speed flag rejects.
            let marker = json!({"schema_version": 1, "timing": wire});
            let (rec_bad, prog_bad) = make_ctx(vec![timed_stack_ability(!sorcery_speed, marker)]);
            let v6_bad = LoweringContext::new(&rec_bad, &prog_bad, 6);
            assert!(lower_activation(&v6_bad, &prog_bad.abilities[0]).is_err());
        }

        // Wrong schema_version or unknown timing string stays rejected.
        for bad_marker in [
            json!({"schema_version": 3, "timing": "opponents_sorcery"}),
            json!({"schema_version": 1, "timing": "unknown_timing"}),
        ] {
            let (rec, prog) = make_ctx(vec![timed_stack_ability(false, bad_marker)]);
            let v6 = LoweringContext::new(&rec, &prog, 6);
            assert!(lower_activation(&v6, &prog.abilities[0]).is_err());
        }
    }

    fn empty_predicate(types_any: &[&str], zones: &[&str]) -> Value {
        json!({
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
            "types_all": [],
            "types_any": types_any,
            "zones": zones
        })
    }

    fn activation_permission_ability(caps: &[&str], handler: Value) -> AbilityIR {
        AbilityIR {
            event: "activation.permission".into(),
            active_zone: "battlefield".into(),
            capability_dependencies: caps.iter().map(|s| (*s).to_string()).collect(),
            handlers: vec![handler],
            ..AbilityIR::default()
        }
    }

    #[test]
    fn activation_permission_lowers_fixed_public_and_chosen_name_envelopes() {
        let fixed_query = activation_permission_ability(
            &["activation.restriction.fixed_public_query"],
            json!({
                "ability_scope": "all",
                "controller_relation": "any",
                "event": "activation.permission",
                "handler_id": "restriction.activation.fixed-public.v1",
                "predicate": empty_predicate(&["artifact"], &["battlefield"]),
                "prevents_untap": false,
                "schema_version": 1,
                "subject_relation": "query"
            }),
        );
        let attached_untap = activation_permission_ability(
            &[
                "activation.restriction.fixed_public_query",
                "untap.step.static_participation",
            ],
            json!({
                "ability_scope": "all",
                "controller_relation": "any",
                "event": "activation.permission",
                "handler_id": "restriction.activation.fixed-public.v1",
                "predicate": empty_predicate(&[], &[]),
                "prevents_untap": true,
                "schema_version": 1,
                "subject_relation": "enchanted_object"
            }),
        );
        let player_restriction = activation_permission_ability(
            &[
                "actions.restriction.static_player",
                "activation.restriction.fixed_public_query",
            ],
            json!({
                "ability_scope": "all",
                "controller_relation": "source_opponents",
                "event": "activation.permission",
                "handler_id": "restriction.activation.fixed-public.v1",
                "player_restriction": {"kind": "source_turn_opponents", "schema_version": 1},
                "predicate": empty_predicate(&["artifact", "creature", "enchantment"], &["battlefield"]),
                "prevents_untap": false,
                "schema_version": 1,
                "subject_relation": "query"
            }),
        );
        let chosen_name_nonmana = activation_permission_ability(
            &["activation.restriction.chosen_name_nonmana"],
            json!({
                "ability_scope": "nonmana",
                "event": "activation.permission",
                "handler_id": "restriction.activation.chosen-name-nonmana.v1",
                "schema_version": 1,
                "source_name_relation": "chosen_name"
            }),
        );

        let (rec, prog) = make_ctx(vec![
            fixed_query,
            attached_untap,
            player_restriction,
            chosen_name_nonmana,
        ]);
        let v6 = LoweringContext::new(&rec, &prog, 6);
        let v5 = LoweringContext::new(&rec, &prog, 5);

        let q = parse_activation_permission_rule(&v6, &prog.abilities[0])
            .expect("fixed query")
            .expect("some");
        assert_eq!(q.scope, ActivationBanScope::All);
        assert_eq!(q.subject_relation, ActivationBanSubjectRelation::Query);
        assert_eq!(q.predicate_types_any, vec!["artifact"]);
        assert!(matches!(lower_fixed_activation_ban(&q).unwrap(),
            np_card_program::artifacts::AbilityKind::ProhibitArtifactActivations));
        let mut bad = q.clone();
        bad.prevents_untap = true;
        assert!(lower_fixed_activation_ban(&bad).is_err());

        let a = parse_activation_permission_rule(&v6, &prog.abilities[1])
            .expect("attached untap")
            .expect("some");
        assert_eq!(a.subject_relation, ActivationBanSubjectRelation::EnchantedObject);
        assert!(a.prevents_untap);
        assert!(matches!(lower_fixed_activation_ban(&a).unwrap(),
            np_card_program::artifacts::AbilityKind::AttachedActivationRule { .. }));
        let mut activation_only = a.clone();
        activation_only.prevents_untap = false;
        assert_eq!(lower_fixed_activation_ban(&activation_only).unwrap(),
            lower_fixed_activation_ban(&a).unwrap());

        let p = parse_activation_permission_rule(&v6, &prog.abilities[2])
            .expect("player restriction")
            .expect("some");
        assert!(p.bans_opponent_permanent_activations());
        let mut wrong = p.clone();
        wrong.predicate_types_any.pop();
        assert!(!wrong.bans_opponent_permanent_activations());
        wrong = p.clone();
        wrong.controller_relation = ActivationBanControllerRelation::Any;
        assert!(!wrong.bans_opponent_permanent_activations());
        assert_eq!(
            p.controller_relation,
            ActivationBanControllerRelation::SourceOpponents
        );
        assert_eq!(
            p.player_restriction,
            Some(ActivationBanPlayerRestriction::SourceTurnOpponents)
        );

        let c = parse_activation_permission_rule(&v6, &prog.abilities[3])
            .expect("chosen name nonmana")
            .expect("some");
        assert_eq!(c.scope, ActivationBanScope::Nonmana);
        assert_eq!(c.subject_relation, ActivationBanSubjectRelation::ChosenName);

        // Schema v5 fails closed for activation.permission.
        assert!(parse_activation_permission_rule(&v5, &prog.abilities[0]).is_err());
    }

    #[test]
    fn battlefield_activation_bans_bind_exact_source_scope_and_filters() {
        use np_card_program::artifacts::{BattlefieldActivationBanScope, CardType};
        let (record, program) = make_ctx(vec![]);
        let ctx = LoweringContext::new(&record, &program, 6);
        let query = |scope: &str, controller: &str, predicate: Value| {
            activation_permission_ability(
                &["activation.restriction.fixed_public_query"],
                json!({
                    "ability_scope":scope, "controller_relation":controller,
                    "event":"activation.permission",
                    "handler_id":"restriction.activation.fixed-public.v1",
                    "predicate":predicate, "prevents_untap":false, "schema_version":1,
                    "subject_relation":"query",
                }),
            )
        };
        let lower = |ability: &AbilityIR| {
            let spec = parse_activation_permission_rule(&ctx, ability)?.unwrap();
            lower_fixed_activation_ban(&spec)
        };
        let nonmana = query("nonmana", "any", empty_predicate(&["artifact", "creature"], &["battlefield"]));
        assert_eq!(lower(&nonmana).unwrap(), AbilityKind::BattlefieldActivationBan {
            types_any:vec![CardType::Creature, CardType::Artifact],
            scope:BattlefieldActivationBanScope::Nonmana, opponents_only:false,
        });
        let opponent = query("all", "source_opponents", empty_predicate(&["creature"], &["battlefield"]));
        assert_eq!(lower(&opponent).unwrap(), AbilityKind::BattlefieldActivationBan {
            types_any:vec![CardType::Creature],
            scope:BattlefieldActivationBanScope::All, opponents_only:true,
        });
        let mut planeswalkers = empty_predicate(&[], &["battlefield"]);
        planeswalkers["types_all"] = json!(["planeswalker"]);
        let loyalty = query("loyalty", "any", planeswalkers);
        assert_eq!(lower(&loyalty).unwrap(), AbilityKind::BattlefieldActivationBan {
            types_any:vec![CardType::Planeswalker],
            scope:BattlefieldActivationBanScope::Loyalty, opponents_only:false,
        });

        for types in [json!(["artifact","artifact"]),json!(["instant"])] {
            let mut wrong = nonmana.clone();
            wrong.handlers[0]["predicate"]["types_any"] = types;
            assert!(lower(&wrong).is_err());
        }
        let mut wrong = nonmana;
        wrong.handlers[0]["predicate"]["zones"] = json!(["hand"]);
        assert!(lower(&wrong).is_err());
        let mut wrong = loyalty;
        wrong.handlers[0]["predicate"]["types_any"] = json!(["artifact"]);
        assert!(lower(&wrong).is_err());
    }

    #[test]
    fn boast_permission_requires_the_exact_static_capability() {
        let (record, program) = make_ctx(vec![]);
        let ctx = LoweringContext::new(&record, &program, 6);
        let mut ability = activation_permission_ability(
            &["activation.boast.controlled_twice_on_your_turn"],
            json!({"event":"activation.permission","handler_id":"permission.activation.boast-twice.v1","schema_version":1}),
        );
        assert_eq!(lower_boast_permission(&ctx, &ability).unwrap(),
            Some(AbilityKind::AllowControlledCreatureBoastTwice));
        ability.handlers[0]["extra_activations"] = json!(2);
        assert!(lower_boast_permission(&ctx, &ability).is_err());
        ability.handlers[0].as_object_mut().unwrap().remove("extra_activations");
        ability.capability_dependencies.clear();
        assert!(lower_boast_permission(&ctx, &ability).is_err());
    }

    #[test]
    fn player_activation_bans_authenticate_the_actor_and_cycling_operands() {
        use np_card_program::artifacts::PlayerActivationBanScope;
        let (record, program) = make_ctx(vec![]);
        let ctx = LoweringContext::new(&record, &program, 6);
        let mut cycling = activation_permission_ability(
            &["activation.restriction.fixed_public_query"],
            json!({
                "ability_scope":"cycling", "controller_relation":"any",
                "event":"activation.permission", "handler_id":"restriction.activation.fixed-public.v1",
                "predicate":empty_predicate(&[], &[]), "prevents_untap":false, "schema_version":1,
                "subject_relation":"cycling_players",
            }),
        );
        let lower = |ability: &AbilityIR| {
            let spec = parse_activation_permission_rule(&ctx, ability)?.unwrap();
            lower_fixed_activation_ban(&spec)
        };
        assert_eq!(lower(&cycling).unwrap(), AbilityKind::PlayerActivationBan {
            scope: PlayerActivationBanScope::Cycling,
        });
        cycling.handlers[0]["ability_scope"] = json!("all");
        assert!(lower(&cycling).is_err());
        cycling.handlers[0]["subject_relation"] = json!("actor");
        cycling.handlers[0]["player_restriction"] = json!({"kind":"actor_other_turn","schema_version":1});
        cycling.capability_dependencies.push("actions.restriction.static_player".into());
        assert_eq!(lower(&cycling).unwrap(), AbilityKind::PlayerActivationBan {
            scope: PlayerActivationBanScope::DuringOtherPlayersTurn,
        });
        cycling.handlers[0]["predicate"]["zones"] = json!(["battlefield"]);
        assert!(lower(&cycling).is_err());
    }

    #[test]
    fn activation_permission_rejects_missing_caps_and_extra_predicate_filters() {
        let missing_cap = activation_permission_ability(
            &[],
            json!({
                "ability_scope": "all",
                "controller_relation": "any",
                "event": "activation.permission",
                "handler_id": "restriction.activation.fixed-public.v1",
                "predicate": empty_predicate(&["artifact"], &["battlefield"]),
                "prevents_untap": false,
                "schema_version": 1,
                "subject_relation": "query"
            }),
        );
        let mut pred = empty_predicate(&["artifact"], &["battlefield"]);
        pred["colors_any"] = json!(["red"]);
        let unsupported_filter = activation_permission_ability(
            &["activation.restriction.fixed_public_query"],
            json!({
                "ability_scope": "all",
                "controller_relation": "any",
                "event": "activation.permission",
                "handler_id": "restriction.activation.fixed-public.v1",
                "predicate": pred,
                "prevents_untap": false,
                "schema_version": 1,
                "subject_relation": "query"
            }),
        );
        let (rec, prog) = make_ctx(vec![missing_cap, unsupported_filter]);
        let v6 = LoweringContext::new(&rec, &prog, 6);
        assert!(parse_activation_permission_rule(&v6, &prog.abilities[0]).is_err());
        assert!(parse_activation_permission_rule(&v6, &prog.abilities[1]).is_err());
    }

    #[test]
    fn random_discard_payment_lowers_on_v6_and_rejects_v5_and_mismatch() {
        let eff = vec![json!({"op": "life", "player": "$controller", "delta": 1})];
        let mut ab = zero_mana_ability("Discard two cards at random", eff);
        if let Some(payload) = ab.handlers[0].get_mut("ability").and_then(Value::as_object_mut) {
            payload.insert("random_discard_payment".into(), json!(2));
        }
        if let Some(schema) = ab.cost_schema.as_mut().and_then(Value::as_object_mut) {
            schema.insert("random_discard_payment".into(), json!(2));
        }
        let (rec, prog) = make_ctx(vec![ab.clone()]);
        let v6 = LoweringContext::new(&rec, &prog, 6);
        let v5 = LoweringContext::new(&rec, &prog, 5);

        assert!(lower_activation(&v6, &prog.abilities[0]).expect("v6 lower").is_some());
        let costs = lower_object_costs(&v6, &prog.abilities[0])
            .expect("v6 costs")
            .expect("some CostSpec");
        assert_eq!(costs.random_discard, 2);

        assert!(lower_activation(&v5, &prog.abilities[0]).is_err());
        assert!(lower_object_costs(&v5, &prog.abilities[0]).is_err());

        let mut mismatch = ab;
        if let Some(schema) = mismatch.cost_schema.as_mut().and_then(Value::as_object_mut) {
            schema.insert("random_discard_payment".into(), json!(1));
        }
        let (m_rec, m_prog) = make_ctx(vec![mismatch]);
        let m_v6 = LoweringContext::new(&m_rec, &m_prog, 6);
        assert!(lower_activation(&m_v6, &m_prog.abilities[0]).is_err());
        assert!(lower_object_costs(&m_v6, &m_prog.abilities[0]).is_err());
    }

    #[test]
    fn untap_source_battlefield_stack_activation_requires_matching_cost_schema() {
        let key = "00000000-0000-0000-0000-000000000009:ability:ab1".to_string();
        let mana = np_card_program::artifacts::ManaCost {
            generic: 2,
            colored: [0; 6],
        };
        let meta = SourceMeta {
            ability_id: "ab1".to_string(),
            line_index: 0,
            oracle_line: "{2}, {Q}: Effect.".to_string(),
            cost_text: "{2}, {Q}".to_string(),
            effect_text: "Effect.".to_string(),
        };
        let mana_json = mana_cost_to_json(mana);
        let flags = ActivationFlags {
            tap_source: false,
            sacrifice_source: false,
            mana_ability: false,
            sorcery_speed: false,
        };
        let mut seed = Map::new();
        seed.insert("builtin_semantic_key".into(), json!(&key));
        seed.insert("fixed_mana_outputs".into(), json!([]));
        seed.insert("color_set_mana_output".into(), Value::Null);
        seed.insert("mana_spend_restriction".into(), Value::Null);
        seed.insert("target_schema".into(), Value::Null);
        let mut payload = expected_catalog_map(&meta, &mana_json, flags, &seed);
        payload.insert("untap_source".into(), json!(true));
        let mut cost_schema = expected_cost_schema(
            &mana_json,
            "{2}, {Q}",
            false,
            false,
            false,
            false,
            0,
            None,
            None,
            None,
            None,
            None,
            None,
        );
        cost_schema
            .as_object_mut()
            .expect("cost_schema object")
            .insert("untap_source".into(), json!(true));
        let ab = AbilityIR {
            key,
            ability_id: "ability:ab1".to_string(),
            face_id: Some("front".to_string()),
            event: "activate".to_string(),
            active_zone: "battlefield".to_string(),
            trust_level: "trusted".to_string(),
            capability_dependencies: vec![],
            effects: vec![json!({"op": "life", "player": "$controller", "delta": 1})],
            handlers: vec![catalog_envelope(Value::Object(payload))],
            cost_schema: Some(cost_schema),
            ..AbilityIR::default()
        };

        let (rec, prog) = make_ctx(vec![ab.clone()]);
        let v6 = LoweringContext::new(&rec, &prog, 6);
        let AbilityKind::Activated { activation } = lower_activation(&v6, &prog.abilities[0])
            .expect("v6 untap_source lowers")
            .expect("Some(Activated)")
        else {
            panic!("expected Activated");
        };
        assert!(activation.cost.untap_source);
        assert!(!activation.cost.tap_source);
        assert_eq!(activation.timing, ActivationTiming::Priority);

        // Schema v5 rejects untap_source.
        let v5 = LoweringContext::new(&rec, &prog, 5);
        assert!(lower_activation(&v5, &prog.abilities[0]).is_err());

        // Mismatched cost_schema.untap_source fails closed.
        let mut mismatch = ab.clone();
        mismatch
            .cost_schema
            .as_mut()
            .and_then(Value::as_object_mut)
            .expect("cost_schema object")
            .insert("untap_source".into(), json!(false));
        let (m_rec, m_prog) = make_ctx(vec![mismatch]);
        let m_v6 = LoweringContext::new(&m_rec, &m_prog, 6);
        assert!(lower_activation(&m_v6, &m_prog.abilities[0]).is_err());

        // Compact cost_schema omitting untap_source cannot bypass the check.
        let mut compact = ab;
        compact.cost_schema = Some(json!({"mana": "{2}"}));
        let (c_rec, c_prog) = make_ctx(vec![compact]);
        let c_v6 = LoweringContext::new(&c_rec, &c_prog, 6);
        assert!(lower_activation(&c_v6, &c_prog.abilities[0]).is_err());
    }

    #[test]
    fn boast_activation_requires_matching_cost_schema_and_binds_attack_and_limit() {
        let key = "00000000-0000-0000-0000-000000000009:ability:ab1".to_string();
        let mut colored = [0u16; 6];
        colored[ManaColor::White.index()] = 1;
        let mana = np_card_program::artifacts::ManaCost {
            generic: 1,
            colored,
        };
        let attack_cond = json!([{"kind": "source_attacked_this_turn", "minimum": null, "card_type": null}]);
        let meta = SourceMeta {
            ability_id: "ab1".to_string(),
            line_index: 0,
            oracle_line: "Boast — {1}{W}: Effect.".to_string(),
            cost_text: "{1}{W}".to_string(),
            effect_text: "Effect.".to_string(),
        };
        let mana_json = mana_cost_to_json(mana);
        let flags = ActivationFlags {
            tap_source: false,
            sacrifice_source: false,
            mana_ability: false,
            sorcery_speed: false,
        };
        let mut seed = Map::new();
        seed.insert("builtin_semantic_key".into(), json!(&key));
        seed.insert("fixed_mana_outputs".into(), json!([]));
        seed.insert("color_set_mana_output".into(), Value::Null);
        seed.insert("mana_spend_restriction".into(), Value::Null);
        seed.insert("target_schema".into(), Value::Null);
        let mut payload = expected_catalog_map(&meta, &mana_json, flags, &seed);
        payload.insert("activation_conditions".into(), attack_cond);
        payload.insert("activation_limit".into(), json!("once_per_turn"));
        payload.insert("boast".into(), json!(true));
        let mut cost_schema = expected_cost_schema(
            &mana_json,
            "{1}{W}",
            false,
            false,
            false,
            false,
            0,
            None,
            None,
            None,
            None,
            None,
            Some("once_per_turn"),
        );
        cost_schema
            .as_object_mut()
            .expect("cost_schema object")
            .insert("boast".into(), json!(true));
        let ab = AbilityIR {
            key,
            ability_id: "ability:ab1".to_string(),
            face_id: Some("front".to_string()),
            event: "activate".to_string(),
            active_zone: "battlefield".to_string(),
            trust_level: "trusted".to_string(),
            capability_dependencies: vec![
                "activation.boast.fixed_restrictions".to_string(),
                "activation.usage.once_per_turn".to_string(),
            ],
            effects: vec![json!({"op": "life", "player": "$controller", "delta": 1})],
            handlers: vec![catalog_envelope(Value::Object(payload))],
            cost_schema: Some(cost_schema),
            ..AbilityIR::default()
        };

        let (rec, prog) = make_ctx(vec![ab.clone()]);
        let v6 = LoweringContext::new(&rec, &prog, 6);
        let AbilityKind::Activated { activation } = lower_activation(&v6, &prog.abilities[0])
            .expect("v6 boast lowers")
            .expect("Some(Activated)")
        else {
            panic!("expected Activated");
        };
        assert_eq!(
            activation.requirements.condition,
            Some(np_card_program::artifacts::quantity::PublicCondition::SourceAttackedThisTurn)
        );
        assert_eq!(
            activation.requirements.limit,
            Some(ActivationUseLimit::OncePerTurn)
        );
        assert!(activation.requirements.extra_limits.is_empty());

        // Schema v5 rejects boast.
        let v5 = LoweringContext::new(&rec, &prog, 5);
        assert!(lower_activation(&v5, &prog.abilities[0]).is_err());

        // Missing cost_schema.boast fails closed.
        let mut missing = ab.clone();
        missing
            .cost_schema
            .as_mut()
            .and_then(Value::as_object_mut)
            .expect("cost_schema object")
            .remove("boast");
        let (mi_rec, mi_prog) = make_ctx(vec![missing]);
        let mi_v6 = LoweringContext::new(&mi_rec, &mi_prog, 6);
        assert!(lower_activation(&mi_v6, &mi_prog.abilities[0]).is_err());

        // Mismatched cost_schema.boast: false fails closed.
        let mut mismatch = ab.clone();
        mismatch
            .cost_schema
            .as_mut()
            .and_then(Value::as_object_mut)
            .expect("cost_schema object")
            .insert("boast".into(), json!(false));
        let (mm_rec, mm_prog) = make_ctx(vec![mismatch]);
        let mm_v6 = LoweringContext::new(&mm_rec, &mm_prog, 6);
        assert!(lower_activation(&mm_v6, &mm_prog.abilities[0]).is_err());

        // Compact cost_schema omitting boast cannot bypass the check.
        let mut compact = ab;
        compact.cost_schema = Some(json!({"mana": "{1}{W}"}));
        let (c_rec, c_prog) = make_ctx(vec![compact]);
        let c_v6 = LoweringContext::new(&c_rec, &c_prog, 6);
        assert!(lower_activation(&c_v6, &c_prog.abilities[0]).is_err());
    }
}
