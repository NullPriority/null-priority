//! Lower source-bound continuous characteristic abilities into `_np_rules_native::game::artifacts::*`.
//!
//! Covers anthems, fixed-query keyword/protection/ability grants, public-query and
//! recipient-quantity anthems, public-state conditional modifiers and `EquipGrant`
//! (e.g. `Puresteel Paladin`), attached fixed/quantified/form/color/type/ability/protection
//! modifiers, soulbond paired grants, printed protection, color- and quality-qualified
//! hexproof, Changeling all-creature-types CDAs, CR 711 `leveler-bands-v1`, self-query
//! characteristic modifiers, chosen-color anthems/grants, and unlimited hand size.

use serde_json::Value;

use super::context::{
    LoweringContext, LoweringError, LoweringResult, exact_str, exact_u64, is_version_one,
};
use super::input::AbilityIR;

use _np_rules_native::game::artifacts::AbilityKind;

mod common;
mod query;
pub(crate) mod grants;
pub(crate) mod attachment;
mod anthem;
mod declarations;
mod conditionals;
pub(crate) mod printed_keywords;
pub(crate) mod static_effects;

pub use printed_keywords::{
    lower_changeling, lower_power_toughness_definition, lower_printed_combat_keyword_triggers,
    lower_printed_keyword_handlers, lower_printed_protection, lower_printed_qualified_hexproof,
    lower_self_query_characteristic_modifier,
};

use common::{RecipientKind, has_exact_keys, is_attached_source, require_static_shell};
use grants::lower_opponent_keyword_prohibition;
use attachment::{
    HANDLER_ATTACHED_CONTROL, lower_attached_control, lower_attached_like,
    lower_paired_attached_conditional, lower_paired_attached_declaration, lower_qualified_attached,
};
use anthem::{
    lower_anthem, lower_anthem_v1, lower_chosen_anthem, lower_fixed_query_grant,
    lower_fixed_query_granted_ability, lower_public_query_anthem, lower_recipient_quantity_anthem,
    lower_shared_creature_name_anthem, lower_shared_creature_type_anthem,
    lower_source_counter_anthem_v3,
};
use declarations::{
    lower_attached_declaration_component_member, lower_block_capacity_static,
    lower_bound_declaration_rules, lower_bound_declaration_rules_member,
    lower_declaration_fragment_public_state, lower_declaration_requirement_component_members,
};
use conditionals::{
    lower_composite_grant, lower_conditional, lower_conditional_grant_v2, lower_conditional_group,
    lower_public_state_keywords_v7,
};
use static_effects::{
    HANDLER_STATION_SYMBOLS, lower_basic_land_type_add_all_lands, lower_basic_land_type_addition,
    lower_conditional_creature_type_removal, lower_controller_experience, lower_counter_prohibition,
    lower_daybound_nightbound_static, lower_fixed_hand_size_adjustment, lower_fixed_setting,
    lower_legend_rule_exemption, lower_leveler_bands, lower_station_symbols,
    lower_trigger_multiplier, lower_unlimited_hand_size,
};

pub(super) const EVENT_EVALUATE: &str = "characteristics.evaluate";
pub(super) const EVENT_CONTINUOUS: &str = "continuous";

pub(super) const HANDLER_ANTHEM_V1: &str = "continuous.anthem.power_toughness.v1";
pub(super) const HANDLER_ANTHEM: &str = "continuous.anthem.fixed-query.v2";
pub(super) const HANDLER_QUANTIFIED_ANTHEM: &str = "continuous.anthem.live-quantity.v1";
pub(super) const HANDLER_RECIPIENT_ANTHEM: &str = "continuous.anthem.recipient-quantity.v1";
pub(super) const HANDLER_SOURCE_COUNTER_ANTHEM_V3: &str = "continuous.anthem.source-counter-query.v3";
pub(super) const HANDLER_SHARED_CREATURE_TYPE_ANTHEM: &str = "continuous.anthem.shared-creature-type.v1";
pub(super) const HANDLER_SHARED_CREATURE_NAME_ANTHEM: &str = "continuous.anthem.shared-creature-name.v1";
pub(super) const HANDLER_BASIC_LAND_TYPE_ADDITION: &str = "continuous.basic_land_type.fixed-addition.v1";
pub(super) const HANDLER_BASIC_LAND_TYPE_ADD_ALL_LANDS: &str = "continuous.basic_land_type.add_all_lands.v1";
pub(super) const HANDLER_CONTROLLER_EXPERIENCE: &str = "continuous.characteristics.controller-experience.v1";
pub(super) const HANDLER_ATTACHED: &str = "continuous.attached.fixed-characteristics.v1";
pub(super) const HANDLER_QUALIFIED_ATTACHED: &str = "continuous.attached.qualified-characteristics.v1";
pub(super) const HANDLER_PAIRED: &str = "continuous.soulbond.paired-grant.v1";
pub(super) const HANDLER_CONDITIONAL: &str = "continuous.characteristics.fixed-public-state.v1";
pub(super) const HANDLER_CONDITIONAL_V2: &str = "continuous.characteristics.fixed-public-state.v2";
pub(super) const HANDLER_PUBLIC_STATE_KEYWORDS: &str =
    "continuous.characteristics.public-state-keywords.v1";
pub(super) const HANDLER_FIXED_SETTING_V1: &str = "continuous.characteristics.fixed-public-setting.v1";
pub(super) const HANDLER_FIXED_SETTING_V2: &str = "continuous.characteristics.fixed-public-setting.v2";
pub(super) const HANDLER_KEYWORD_GRANT: &str = "continuous.ability.fixed-query-keyword-grant.v1";
pub(super) const HANDLER_COMMANDER_KEYWORD_GRANT: &str = "continuous.ability.commander-keyword-grant.v1";
pub(super) const HANDLER_DISJOINT_NEGATIVE_GRANT: &str =
    "continuous.ability.disjoint-negative-keyword-grant.v1";
pub(super) const HANDLER_OPPONENT_KEYWORD_PROHIBITION: &str =
    "continuous.ability.opponent-keyword-prohibition.v1";
pub(super) const HANDLER_FIXED_QUERY_PROTECTION_GRANT: &str =
    "continuous.ability.fixed-query-protection-grant.v2";
pub(super) const HANDLER_FIXED_QUERY_ABILITY_GRANT: &str = "continuous.ability.fixed-query-grant.v1";
pub(super) const HANDLER_FIXED_QUERY_CHAR_GRANT: &str = "continuous.characteristics.fixed-query-grant.v1";
pub(super) const HANDLER_FIXED_QUERY_CHAR_PROTECTION_GRANT: &str =
    "continuous.characteristics.fixed-query-protection-grant.v2";
pub(super) const HANDLER_CHOSEN_DESIGNATION: &str = "continuous.characteristics.chosen-designation.v1";
pub(super) const HANDLER_SELF_QUERY_MODIFIER: &str = "ability.static.query-characteristic-modifier.v1";
pub(super) const HANDLER_PT_DEF: &str = "ability.static.query-power-toughness-definition.v1";
pub(super) const HANDLER_CONDITIONAL_TYPE_REMOVAL: &str =
    "continuous.characteristics.conditional-creature-type-removal.v1";
pub(super) const HANDLER_LEVELER_BANDS: &str = "continuous.characteristics.leveler-bands.v1";
pub(super) const HANDLER_COMPONENT_SCOPE: &str = "ability.static.component-scope.v1";
pub(super) const HANDLER_BOUND_DECLARATION_RULES: &str = "ability.static.bound-declaration-rules.v1";
pub(super) const HANDLER_DECLARATION_COMPONENT: &str = "ability.static.declaration-restriction-component.v1";
pub(super) const HANDLER_DECLARATION_REQ_COMPONENT: &str =
    "ability.static.declaration-requirement-component.v1";
pub(super) const HANDLER_BLOCK_CAPACITY_STATIC: &str = "ability.static.block-capacity.v1";
pub(super) const HANDLER_BLOCK_CAPACITY_PUBLIC_STATE: &str = "continuous.block-capacity.public-state.v1";
pub(super) const HANDLER_DEFENDER_PERMISSION_PUBLIC_STATE: &str =
    "continuous.defender-permission.public-state.v1";
pub(super) const HANDLER_COMPOSITE_GRANT: &str = "continuous.characteristics.composite-grant.v1";
pub(super) const HANDLER_UNLIMITED_HAND_SIZE: &str = "rule.cleanup.no-maximum-hand-size.v1";
pub(super) const HANDLER_FIXED_HAND_SIZE_ADJUSTMENT: &str = "rule.cleanup.fixed-hand-size-adjustment.v1";
pub(super) const HANDLER_TRIGGER_MULTIPLIER: &str = "ability.static.trigger-multiplier.v1";
pub(super) const HANDLER_START_YOUR_ENGINES: &str = "ability.static.start-your-engines.v1";
pub(super) const HANDLER_PRINTED_PROTECTION: &str = "ability.static.protection.v1";
pub(super) const HANDLER_PRINTED_WARD: &str = "ability.trigger.ward.v1";
pub(super) const HANDLER_PRINTED_WARD_NONMANA: &str = "ability.trigger.ward.fixed-nonmana.v1";
pub(super) const HANDLER_PRINTED_WARD_SACRIFICE: &str = "ability.trigger.ward.fixed-sacrifice.v1";
pub(super) const HANDLER_PRINTED_TOXIC: &str = "ability.static.toxic.v1";
pub(super) const HANDLER_PRINTED_FLANKING: &str = "ability.trigger.flanking.v1";
pub(super) const HANDLER_PRINTED_EXALTED: &str = "ability.trigger.exalted.v1";
pub(super) const HANDLER_PRINTED_BUSHIDO: &str = "ability.trigger.bushido.v1";
pub(super) const HANDLER_PRINTED_MENTOR: &str = "ability.trigger.mentor.v1";
pub(super) const HANDLER_PRINTED_BATTLE_CRY: &str = "ability.trigger.battle_cry.v1";
pub(super) const HANDLER_PRINTED_MELEE: &str = "ability.trigger.melee.v1";
pub(super) const HANDLER_PRINTED_RAMPAGE: &str = "ability.trigger.rampage.v1";
pub(super) const HANDLER_PRINTED_TRAINING: &str = "ability.trigger.training.v1";
pub(super) const HANDLER_PRINTED_DETHRONE: &str = "ability.trigger.dethrone.v1";
pub(super) const HANDLER_CHANGELING: &str = "ability.static.all-creature-types-characteristic-definition.v1";

pub(super) const CAP_FIXED_ANTHEM: &str = "continuous.power_toughness.fixed_anthem";
pub(super) const CAP_QUANTIFIED_ANTHEM: &str = "continuous.power_toughness.live_quantity";
pub(super) const CAP_RECIPIENT_ANTHEM: &str = "continuous.power_toughness.recipient_quantity";
pub(super) const CAP_SHARED_TYPE_ANTHEM: &str = "continuous.power_toughness.recipient_shared_type";
pub(super) const CAP_SHARED_NAME_ANTHEM: &str = "continuous.power_toughness.recipient_shared_name";
pub(super) const CAP_KEYWORD_GRANT: &str = "continuous.ability.fixed_query_keyword_grant";
pub(super) const CAP_COMMANDER_DESIGNATION: &str = "state_query.commander.permanent_designation";
pub(super) const CAP_FIXED_QUERY_GRANT: &str = "continuous.ability.fixed_query_grant";
pub(super) const CAP_COMPOSITE_GRANT: &str = "continuous.ability.fixed_composite_grant";
pub(super) const CAP_CHOSEN_DESIGNATION: &str = "continuous.characteristics.chosen_designation";
pub(super) const CAP_UNLIMITED_HAND_SIZE: &str = "hand.cleanup.no_maximum";
pub(super) const CAP_FIXED_HAND_SIZE_ADJUSTMENT: &str = "hand.cleanup.fixed_adjustment";
pub(super) const CAP_ATTACHED_FIXED: &str = "continuous.attached.fixed_characteristics";
pub(super) const CAP_QUALIFIED_ATTACHED: &str = "continuous.attached.qualified_characteristics";
pub(super) const CAP_SOULBOND_GRANT: &str = "continuous.soulbond.paired_grant";
pub(super) const CAP_SOULBOND_PAIRING: &str = "pairing.soulbond";
pub(super) const CAP_CONDITIONAL: &str = "continuous.characteristics.fixed_public_state";
pub(super) const CAP_CONDITIONAL_GRANT: &str = "continuous.ability.fixed_public_state_grant";
pub(super) const CAP_CONDITIONAL_RECIPIENTS: &str = "continuous.characteristics.conditional_recipients";
pub(super) const CAP_FIXED_SETTING: &str = "continuous.characteristics.fixed_public_setting";
pub(super) const CAP_OPPONENT_KEYWORD_PROHIBITION: &str = "continuous.ability.opponent_keyword_prohibition";
pub(super) const CAP_BOUND_DECLARATION_RULES: &str = "combat.declaration.bound_static_rules";
pub(super) const CAP_DECLARATION_TYPED: &str = "combat.declaration.typed_components";
pub(super) const CAP_DECLARATION_ALL_BLOCKERS: &str = "combat.requirement.bound_static_all_blockers";
pub(super) const CAP_BLOCK_CAPACITY: &str = "combat.block.capacity";
pub(super) const CAP_DEFENDER_PERMISSION: &str = "combat.attack.defender_permission";
pub(super) const CAP_PROTECTION_DEBT: &str = "protection.typed.debt";
pub(super) const CAP_HEXPROOF_QUALIFIED: &str = "target.protection.hexproof_qualified";
pub(super) const CAP_WARD_GENERIC: &str = "trigger.keyword.ward.fixed_generic";
pub(super) const CAP_WARD_NONMANA: &str = "trigger.keyword.ward.fixed_nonmana";
pub(super) const CAP_WARD_SACRIFICE: &str = "trigger.keyword.ward.fixed_sacrifice";
pub(super) const CAP_TOXIC: &str = "damage.result.toxic";
pub(super) const CAP_FLANKING: &str = "combat.trigger.flanking";
pub(super) const CAP_EXALTED: &str = "combat.trigger.exalted";
pub(super) const CAP_BUSHIDO: &str = "combat.trigger.bushido";
pub(super) const CAP_MENTOR: &str = "counter.producer.mentor";
pub(super) const CAP_BATTLE_CRY: &str = "combat.trigger.battle_cry";
pub(super) const CAP_MELEE: &str = "combat.trigger.melee";
pub(super) const CAP_RAMPAGE: &str = "combat.trigger.rampage";
pub(super) const CAP_TRAINING: &str = "counter.producer.training";
pub(super) const CAP_DETHRONE: &str = "counter.producer.dethrone";
pub(super) const CAP_QUERY_COUNT_MODIFIER: &str = "continuous.characteristics.query_count_modifier";
pub(super) const CAP_PT_DEF: &str = "continuous.characteristics.query_power_toughness_definition";
pub(super) const CAP_CONDITIONAL_TYPE_REMOVAL: &str =
    "continuous.characteristics.conditional_creature_type_removal";
pub(super) const CAP_LEVELER_BANDS: &str = "continuous.characteristics.leveler_bands";
pub(super) const CAP_CHANGELING: &str = "continuous.characteristics.changeling";
pub(super) const CAP_BASIC_LAND_TYPE_ADDITION: &str = "continuous.basic_land_type.fixed_addition";
pub(super) const CAP_BASIC_LAND_TYPE_CREATURE_ADDITION: &str = "continuous.basic_land_type.creature_addition";
pub(super) const CAP_BASIC_LAND_TYPE_ADD_ALL_LANDS: &str = "continuous.basic_land_type.add_all_lands";
pub(super) const CAP_CONTROLLER_EXPERIENCE: &str = "continuous.characteristics.controller_experience_stats";
pub(super) const CAP_QTY_CONTROLLER_EXPERIENCE: &str = "quantity_expression.controller_experience";

pub(super) const TEMPLATE_CHANGELING: &str = "changeling-all-creature-types-characteristic-definition-v1";
pub(super) const TEMPLATE_PRINTED_KEYWORDS: &str = "printed-keyword-list-v1";

/// Dispatch continuous abilities for both `continuous` (changeling, printed protection,
/// qualified hexproof, self-query modifiers) and `characteristics.evaluate` (anthems,
/// public-query & recipient-quantity anthems, attached, paired, conditional, `EquipGrant`,
/// chosen designation, `leveler-bands-v1`, and unlimited hand size).
pub fn lower_continuous(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
) -> LoweringResult<Option<AbilityKind>> {
    if ability.event == EVENT_CONTINUOUS {
        if let Some(kind) = lower_changeling(ctx, ability)? {
            return Ok(Some(kind));
        }
        if let Some(kind) = lower_printed_protection(ctx, ability)? {
            return Ok(Some(kind));
        }
        if let Some(kind) = lower_printed_qualified_hexproof(ctx, ability)? {
            return Ok(Some(kind));
        }
        if let Some(kind) = lower_printed_keyword_handlers(ctx, ability)? {
            return Ok(Some(kind));
        }
        if let Some(kind) = lower_self_query_characteristic_modifier(ctx, ability)? {
            return Ok(Some(kind));
        }
        if let Some(kind) = lower_daybound_nightbound_static(ctx, ability)? {
            return Ok(Some(kind));
        }
        if ctx.schema_version >= 6
            && ability.handlers.len() == 1
            && ability.handlers[0]
                .get("handler_id")
                .and_then(Value::as_str)
                == Some(HANDLER_TRIGGER_MULTIPLIER)
            && is_version_one(&ability.handlers[0]["schema_version"])
        {
            return lower_trigger_multiplier(&ability.handlers[0]).map(Some);
        }
        if ctx.schema_version >= 6
            && ability.handlers.len() == 1
            && ability.handlers[0]
                .get("handler_id")
                .and_then(Value::as_str)
                == Some("ability.static.trigger-participation.v2")
        {
            require_static_shell(ability, EVENT_CONTINUOUS)?;
            if !ability
                .capability_dependencies
                .iter()
                .any(|cap| cap == "trigger.participation.typed_source_event")
            {
                return Err(LoweringError::native(
                    "trigger-participation.v2 missing capability trigger.participation.typed_source_event",
                ));
            }
            let rule = crate::lowering::layouts_extra::type_lines::lower_trigger_participation_v2_handler(
                &ability.handlers[0],
                ctx.schema_version,
            )?;
            if rule.required_faction
                == Some(_np_rules_native::game::artifacts::TriggerMultiplierFaction::Mardu)
                && ![
                    "trigger.participation.mardu_attack_multiplier",
                    "zone.entry.mardu_jeskai_designation",
                ]
                .iter()
                .all(|req| ability.capability_dependencies.iter().any(|cap| cap == *req))
            {
                return Err(LoweringError::native(
                    "trigger-participation.v2 Mardu rule missing required faction capabilities",
                ));
            }
            return Ok(Some(AbilityKind::TriggerMultiplierV2 { rule }));
        }
        if ctx.schema_version >= 6
            && ability.handlers.len() == 1
            && ability.handlers[0]
                .get("handler_id")
                .and_then(Value::as_str)
                == Some(static_effects::prohibitions::HANDLER_TRIGGER_PROHIBITION_V2)
        {
            use _np_rules_native::game::artifacts::{
                TriggerProhibitionKind, TriggerProhibitionRule,
            };
            use static_effects::prohibitions::TriggerProhibitionRuleV2;

            let spec = static_effects::prohibitions::lower_trigger_prohibition_v2(ctx, ability)?;
            let kind = match spec.rule {
                TriggerProhibitionRuleV2::PreventArtifactCreatureEnters => {
                    TriggerProhibitionKind::PreventArtifactCreatureEnters
                }
                TriggerProhibitionRuleV2::PreventCreatureEnters => {
                    TriggerProhibitionKind::PreventCreatureEnters
                }
                TriggerProhibitionRuleV2::PreventCreatureEntersDies => {
                    TriggerProhibitionKind::PreventCreatureEntersDies
                }
                TriggerProhibitionRuleV2::PreventOpponentPermanentEnters => {
                    TriggerProhibitionKind::PreventOpponentPermanentEnters
                }
            };
            return Ok(Some(AbilityKind::TriggerProhibition {
                rule: TriggerProhibitionRule { rule: kind },
            }));
        }
        if ctx.schema_version >= 6
            && ability.handlers.len() == 1
            && ability.handlers[0]
                .get("handler_id")
                .and_then(Value::as_str)
                == Some(static_effects::legend::HANDLER_LEGEND_RULE_EXEMPTION_V1)
        {
            return lower_legend_rule_exemption(ctx, ability).map(Some);
        }
        if ctx.schema_version >= 6
            && ability.handlers.len() == 1
            && ability.handlers[0]
                .get("handler_id")
                .and_then(Value::as_str)
                == Some(static_effects::prohibitions::HANDLER_COUNTER_PROHIBITION_V1)
        {
            return lower_counter_prohibition(ctx, ability).map(Some);
        }
        return Ok(None);
    }

    if let Some(kind) =
        static_effects::prohibitions::try_lower_w8_static_action_permission(ctx, ability)?
    {
        return Ok(Some(kind));
    }

    if ability.event != EVENT_EVALUATE {
        return Ok(None);
    }
    // Keep battlefield-only until `layers/modifiers.rs` `StaticSources::collect` scans `Zone::Command`.
    require_static_shell(ability, EVENT_EVALUATE)?;

    if ability.handlers.len() != 1 {
        let ids = ability.handler_ids();
        if ids.iter().any(|id| id == HANDLER_LEVELER_BANDS) {
            return lower_leveler_bands(ctx, ability).map(Some);
        }
        if ids.iter().any(|id| id == HANDLER_STATION_SYMBOLS) {
            return lower_station_symbols(ctx, ability).map(Some);
        }
        if ability.handlers.len() == 2
            && ids[0] == HANDLER_ATTACHED
            && ids[1] == HANDLER_DECLARATION_COMPONENT
        {
            return lower_paired_attached_declaration(ctx, ability).map(Some);
        }
        if ability.handlers.len() == 2
            && ids[0] == HANDLER_ATTACHED
            && ids[1] == HANDLER_CONDITIONAL
        {
            return lower_paired_attached_conditional(ctx, ability).map(Some);
        }
        return lower_conditional_group(ctx, ability).map(Some);
    }

    let handler = &ability.handlers[0];
    let handler_obj = handler
        .as_object()
        .ok_or_else(|| LoweringError::native("unsupported continuous handler envelope"))?;
    if exact_str(
        handler_obj.get("event").unwrap_or(&Value::Null),
        "handler.event",
    )? != EVENT_EVALUATE
    {
        return Err(LoweringError::native(
            "unsupported continuous handler envelope",
        ));
    }
    let version = exact_u64(
        handler_obj.get("schema_version").unwrap_or(&Value::Null),
        "handler.schema_version",
    )?;
    let handler_id = exact_str(
        handler_obj.get("handler_id").unwrap_or(&Value::Null),
        "handler.handler_id",
    )?;

    match (handler_id, version) {
        (HANDLER_CONDITIONAL, 1) if ctx.schema_version >= 3 => {
            lower_conditional(ctx, ability, handler).map(Some)
        }
        (HANDLER_CONDITIONAL_V2, 2) if ctx.schema_version >= 6 => {
            lower_conditional_grant_v2(ctx, ability, handler).map(Some)
        }
        (HANDLER_PUBLIC_STATE_KEYWORDS, 7) if ctx.schema_version >= 6 => {
            lower_public_state_keywords_v7(ctx, ability, handler).map(Some)
        }
        (HANDLER_FIXED_SETTING_V1, 1) => {
            lower_fixed_setting(ctx, ability, handler, false).map(Some)
        }
        (HANDLER_FIXED_SETTING_V2, 2) => lower_fixed_setting(ctx, ability, handler, true).map(Some),
        (HANDLER_QUALIFIED_ATTACHED, 1) => {
            lower_qualified_attached(ctx, ability, handler).map(Some)
        }
        (HANDLER_ATTACHED_CONTROL, 1) => lower_attached_control(ctx, ability, handler).map(Some),
        (HANDLER_START_YOUR_ENGINES, 1) if ctx.schema_version >= 6 => {
            has_exact_keys(
                handler,
                &["event", "handler_id", "schema_version"],
                "unsupported start-your-engines handler envelope",
            )?;
            Ok(Some(AbilityKind::StartYourEngines))
        }
        (HANDLER_OPPONENT_KEYWORD_PROHIBITION, 1) => {
            lower_opponent_keyword_prohibition(ctx, ability, handler).map(Some)
        }
        (HANDLER_BOUND_DECLARATION_RULES, 1) => {
            if ctx.schema_version >= 6
                && handler_obj
                    .get("fragment")
                    .and_then(|f| f.get("value"))
                    .and_then(|v| v.get("scope"))
                    .is_some()
            {
                lower_bound_declaration_rules_member(ctx, ability, handler)
                    .map(|modifier| Some(AbilityKind::QualifiedContinuous { modifier }))
            } else {
                lower_bound_declaration_rules(ctx, ability, handler).map(Some)
            }
        }
        (HANDLER_DECLARATION_COMPONENT, 1) if ctx.schema_version >= 6 => {
            lower_attached_declaration_component_member(ctx, ability, handler)
                .map(|modifier| Some(AbilityKind::QualifiedContinuous { modifier }))
        }
        (HANDLER_DECLARATION_REQ_COMPONENT, 1) if ctx.schema_version >= 6 => {
            let mut members =
                lower_declaration_requirement_component_members(ctx, ability, handler)?;
            if members.len() == 1 {
                Ok(Some(AbilityKind::QualifiedContinuous {
                    modifier: members.pop().expect("len checked"),
                }))
            } else {
                Ok(Some(AbilityKind::QualifiedContinuousGroup {
                    modifiers: members,
                }))
            }
        }
        (HANDLER_COMPOSITE_GRANT, 1) if ctx.schema_version >= 6 => {
            lower_composite_grant(ctx, ability, handler).map(Some)
        }
        (HANDLER_BLOCK_CAPACITY_STATIC, 1) if ctx.schema_version >= 6 => {
            lower_block_capacity_static(ctx, ability, handler).map(Some)
        }
        (HANDLER_BLOCK_CAPACITY_PUBLIC_STATE, 5) if ctx.schema_version >= 6 => {
            lower_declaration_fragment_public_state(
                ctx,
                ability,
                handler,
                HANDLER_BLOCK_CAPACITY_PUBLIC_STATE,
                5,
                CAP_BLOCK_CAPACITY,
                false,
            )
            .map(Some)
        }
        (HANDLER_DEFENDER_PERMISSION_PUBLIC_STATE, 3) if ctx.schema_version >= 6 => {
            lower_declaration_fragment_public_state(
                ctx,
                ability,
                handler,
                HANDLER_DEFENDER_PERMISSION_PUBLIC_STATE,
                3,
                CAP_DEFENDER_PERMISSION,
                true,
            )
            .map(Some)
        }
        (HANDLER_ANTHEM_V1, 1) => lower_anthem_v1(ctx, ability, handler).map(Some),
        (HANDLER_CHOSEN_DESIGNATION, 1) if ctx.schema_version >= 5 => {
            lower_chosen_anthem(ctx, ability, handler).map(Some)
        }
        (HANDLER_UNLIMITED_HAND_SIZE, 1) if ctx.schema_version >= 5 => {
            lower_unlimited_hand_size(ability, handler).map(Some)
        }
        (HANDLER_FIXED_HAND_SIZE_ADJUSTMENT, 1) => {
            lower_fixed_hand_size_adjustment(ability, handler).map(Some)
        }
        (HANDLER_TRIGGER_MULTIPLIER, 1) if ctx.schema_version >= 6 => {
            lower_trigger_multiplier(handler).map(Some)
        }
        (HANDLER_LEVELER_BANDS, 1) => lower_leveler_bands(ctx, ability).map(Some),
        (HANDLER_STATION_SYMBOLS, 1) if ctx.schema_version >= 6 => {
            lower_station_symbols(ctx, ability).map(Some)
        }
        (HANDLER_CONDITIONAL_TYPE_REMOVAL, 1) => {
            lower_conditional_creature_type_removal(ctx, ability, handler).map(Some)
        }
        (HANDLER_SHARED_CREATURE_TYPE_ANTHEM, 1) if ctx.schema_version >= 6 => {
            lower_shared_creature_type_anthem(ctx, ability, handler).map(Some)
        }
        (HANDLER_BASIC_LAND_TYPE_ADDITION, 1) if ctx.schema_version >= 6 => {
            lower_basic_land_type_addition(ctx, ability, handler).map(Some)
        }
        (HANDLER_BASIC_LAND_TYPE_ADD_ALL_LANDS, 1) if ctx.schema_version >= 6 => {
            lower_basic_land_type_add_all_lands(ctx, ability, handler).map(Some)
        }
        (HANDLER_CONTROLLER_EXPERIENCE, 1) if ctx.schema_version >= 6 => {
            lower_controller_experience(ctx, ability, handler).map(Some)
        }
        (static_effects::combat_assignment::HANDLER_TOUGHNESS_ASSIGNMENT_V1, 1)
            if ctx.schema_version >= 6 =>
        {
            use _np_rules_native::game::artifacts::{
                ToughnessAssignmentRule, ToughnessAssignmentScope,
            };
            let spec = static_effects::combat_assignment::lower_toughness_assignment_v1(
                ctx, ability, handler,
            )?;
            let scope = match spec.scope {
                static_effects::combat_assignment::ToughnessAssignmentScope::Controller => {
                    ToughnessAssignmentScope::Controller
                }
                static_effects::combat_assignment::ToughnessAssignmentScope::Attached => {
                    ToughnessAssignmentScope::Attached
                }
                static_effects::combat_assignment::ToughnessAssignmentScope::All => {
                    ToughnessAssignmentScope::All
                }
                static_effects::combat_assignment::ToughnessAssignmentScope::SelfPermanent => {
                    ToughnessAssignmentScope::SelfPermanent
                }
            };
            Ok(Some(AbilityKind::ToughnessAssignment {
                rule: ToughnessAssignmentRule {
                    scope,
                    during_controller_turn: spec.during_controller_turn,
                    toughness_greater_than_power: spec.toughness_greater_than_power,
                    predicate: spec.predicate,
                },
            }))
        }
        _ => {
            let map = has_exact_keys(
                handler,
                &[
                    "handler_id",
                    "schema_version",
                    "event",
                    "condition",
                    "modifier",
                ],
                &format!("unsupported continuous handler envelope for {handler_id} v{version}"),
            )?;
            match (handler_id, version) {
                (HANDLER_ANTHEM, 2) => lower_anthem(
                    ctx,
                    ability,
                    &map["condition"],
                    &map["modifier"],
                    RecipientKind::Battlefield,
                )
                .map(Some),
                (HANDLER_QUANTIFIED_ANTHEM, 1) if ctx.schema_version >= 6 => {
                    lower_public_query_anthem(ctx, ability, map).map(Some)
                }
                (HANDLER_RECIPIENT_ANTHEM, 1) if ctx.schema_version >= 6 => {
                    lower_recipient_quantity_anthem(ctx, ability, map).map(Some)
                }
                (HANDLER_SOURCE_COUNTER_ANTHEM_V3, 3) if ctx.schema_version >= 6 => {
                    lower_source_counter_anthem_v3(ctx, ability, map).map(Some)
                }
                (HANDLER_SHARED_CREATURE_NAME_ANTHEM, 1) if ctx.schema_version >= 6 => {
                    lower_shared_creature_name_anthem(ctx, ability, map).map(Some)
                }
                (HANDLER_ATTACHED, 1) => {
                    if !is_attached_source(ctx)? {
                        return Err(LoweringError::native(
                            "unsupported attached characteristic descriptor or attachment form",
                        ));
                    }
                    lower_attached_like(
                        ctx,
                        ability,
                        map,
                        "source_attached_object",
                        &[CAP_ATTACHED_FIXED],
                        false,
                        true,
                        true,
                        true,
                    )
                    .map(Some)
                }
                (HANDLER_PAIRED, 1) => {
                    if ctx.schema_version < 6 {
                        return Err(LoweringError::native(
                            "unsupported paired characteristic grant",
                        ));
                    }
                    lower_attached_like(
                        ctx,
                        ability,
                        map,
                        "source_pair",
                        &[CAP_SOULBOND_GRANT, CAP_SOULBOND_PAIRING],
                        true,
                        false,
                        false,
                        true,
                    )
                    .map(Some)
                }
                (HANDLER_FIXED_QUERY_CHAR_GRANT, 1)
                | (HANDLER_KEYWORD_GRANT, 1)
                | (HANDLER_DISJOINT_NEGATIVE_GRANT, 1)
                    if ctx.schema_version >= 5 =>
                {
                    lower_fixed_query_grant(
                        ctx,
                        ability,
                        map,
                        handler_id,
                        RecipientKind::Battlefield,
                    )
                    .map(Some)
                }
                (HANDLER_COMMANDER_KEYWORD_GRANT, 1) if ctx.schema_version >= 6 => {
                    lower_fixed_query_grant(
                        ctx,
                        ability,
                        map,
                        handler_id,
                        RecipientKind::Battlefield,
                    )
                    .map(Some)
                }
                (HANDLER_FIXED_QUERY_PROTECTION_GRANT, 2)
                | (HANDLER_FIXED_QUERY_CHAR_PROTECTION_GRANT, 2)
                    if ctx.schema_version >= 4 =>
                {
                    lower_fixed_query_grant(
                        ctx,
                        ability,
                        map,
                        handler_id,
                        RecipientKind::Battlefield,
                    )
                    .map(Some)
                }
                (HANDLER_FIXED_QUERY_ABILITY_GRANT, 1) => {
                    lower_fixed_query_granted_ability(ctx, ability, handler).map(Some)
                }
                _ => Err(LoweringError::native(format!(
                    "unsupported continuous handler family or version: {handler_id} v{version}"
                ))),
            }
        }
    }
}

#[cfg(test)]
mod tests;
